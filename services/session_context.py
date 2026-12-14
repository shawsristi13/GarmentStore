from dataclasses import dataclass
from uuid import UUID

import streamlit as st

from sqlalchemy import select

from database.db import SessionLocal
from database.identity_models import (
    User,
    Business,
    BusinessMembership,
)


# --------------------------------------------------
# SESSION KEYS
# --------------------------------------------------

USER_ID_KEY = "vyntora_user_id"
BUSINESS_ID_KEY = "vyntora_business_id"


# --------------------------------------------------
# CONTEXT OBJECTS
# --------------------------------------------------

@dataclass(frozen=True)
class UserContext:
    id: UUID
    email: str


@dataclass(frozen=True)
class BusinessContext:
    id: UUID
    name: str
    slug: str
    business_type: str
    currency: str
    timezone: str


@dataclass(frozen=True)
class MembershipContext:
    user: UserContext
    business: BusinessContext
    role: str


# --------------------------------------------------
# AUTHENTICATION ERRORS
# --------------------------------------------------

class SessionContextError(Exception):
    """Raised when authentication or business context is invalid."""


class AuthenticationRequired(SessionContextError):
    """Raised when no valid authenticated user exists."""


class BusinessAccessDenied(SessionContextError):
    """Raised when the user cannot access a business."""


class RolePermissionDenied(SessionContextError):
    """Raised when the user's role lacks permission."""


# --------------------------------------------------
# SESSION HELPERS
# --------------------------------------------------

def _get_session_uuid(key: str):
    """Safely retrieve a UUID from Streamlit session state."""

    value = st.session_state.get(key)

    if value is None:
        return None

    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def set_authenticated_session(user_id: UUID, business_id: UUID):
    """
    Store authenticated identifiers in the server-side
    Streamlit session.

    Call only after successful authentication and
    membership verification.
    """

    if not isinstance(user_id, UUID):
        raise ValueError("Invalid user ID.")

    if not isinstance(business_id, UUID):
        raise ValueError("Invalid business ID.")

    st.session_state[USER_ID_KEY] = str(user_id)
    st.session_state[BUSINESS_ID_KEY] = str(business_id)


def clear_authenticated_session():
    """Remove VYNTORA authentication information."""

    st.session_state.pop(USER_ID_KEY, None)
    st.session_state.pop(BUSINESS_ID_KEY, None)


# --------------------------------------------------
# AUTHENTICATED USER
# --------------------------------------------------

def get_current_user() -> UserContext:
    """
    Retrieve and validate the currently authenticated user.

    Database verification is performed on every call.
    """

    user_id = _get_session_uuid(USER_ID_KEY)

    if user_id is None:
        raise AuthenticationRequired(
            "Please log in to continue."
        )

    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(
                User.id == user_id,
                User.is_active.is_(True),
                User.email_verified_at.is_not(None),
            )
        )

        if user is None:
            clear_authenticated_session()

            raise AuthenticationRequired(
                "Your session is invalid. Please log in again."
            )

        return UserContext(
            id=user.id,
            email=user.email,
        )


# --------------------------------------------------
# BUSINESS MEMBERSHIP
# --------------------------------------------------

def require_business_membership(
    business_id: UUID | None = None,
) -> MembershipContext:
    """
    Verify that the authenticated user has an active
    membership in the selected business.

    The business ID stored in Streamlit session state
    is only a selector. Access is always verified
    against the database.
    """

    user = get_current_user()

    selected_business_id = (
        business_id
        if business_id is not None
        else _get_session_uuid(BUSINESS_ID_KEY)
    )

    if selected_business_id is None:
        raise BusinessAccessDenied(
            "No business has been selected."
        )

    with SessionLocal() as session:
        statement = (
            select(BusinessMembership, Business)
            .join(
                Business,
                Business.id == BusinessMembership.business_id,
            )
            .where(
                BusinessMembership.user_id == user.id,
                BusinessMembership.business_id == selected_business_id,
                BusinessMembership.status == "active",
                Business.status.in_(["active", "trial"]),
            )
        )

        result = session.execute(statement).first()

        if result is None:
            raise BusinessAccessDenied(
                "You do not have access to this business."
            )

        membership, business = result

        return MembershipContext(
            user=user,
            business=BusinessContext(
                id=business.id,
                name=business.name,
                slug=business.slug,
                business_type=business.business_type,
                currency=business.currency,
                timezone=business.timezone,
            ),
            role=membership.role,
        )


# --------------------------------------------------
# CURRENT BUSINESS
# --------------------------------------------------

def get_current_business() -> BusinessContext:
    """Return the currently selected, verified business."""

    membership = require_business_membership()

    return membership.business


# --------------------------------------------------
# ROLE PERMISSIONS
# --------------------------------------------------

def require_role(*allowed_roles: str) -> MembershipContext:
    """
    Require an active business membership with one
    of the specified roles.

    Example:
        require_role("owner", "manager")
    """

    valid_roles = {"owner", "manager", "staff"}

    if not allowed_roles:
        raise ValueError("At least one role is required.")

    if not set(allowed_roles).issubset(valid_roles):
        raise ValueError("Invalid role specified.")

    membership = require_business_membership()

    if membership.role not in allowed_roles:
        raise RolePermissionDenied(
            "You do not have permission to perform this action."
        )

    return membership


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

def logout():
    """Clear the authenticated session and rerun the app."""

    clear_authenticated_session()
    st.rerun()