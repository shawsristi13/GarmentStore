from uuid import UUID

from sqlalchemy import select

from database.db import SessionLocal
from database.identity_models import (
    User,
    Business,
    BusinessMembership,
)
from services.auth import authenticate_user


class LoginError(Exception):
    """Raised when login or workspace lookup fails."""


def list_user_businesses(user_id: UUID) -> list[dict]:
    """Return active workspaces belonging to an authenticated user."""
    if not isinstance(user_id, UUID):
        raise LoginError("Invalid user account.")

    with SessionLocal() as session:
        statement = (
            select(BusinessMembership, Business)
            .join(
                Business,
                Business.id == BusinessMembership.business_id,
            )
            .join(User, User.id == BusinessMembership.user_id)
            .where(
                BusinessMembership.user_id == user_id,
                BusinessMembership.status == "active",
                Business.status.in_(["active", "trial"]),
                User.is_active.is_(True),
                User.email_verified_at.is_not(None),
            )
            .order_by(Business.name.asc(), Business.id.asc())
        )

        results = session.execute(statement).all()

        return [
            {
                "business_id": business.id,
                "business_name": business.name,
                "business_slug": business.slug,
                "business_type": business.business_type,
                "currency": business.currency,
                "timezone": business.timezone,
                "role": membership.role,
            }
            for membership, business in results
        ]


def login_user(email: str, password: str) -> dict:
    """Authenticate credentials and return all accessible workspaces.

    An account with zero workspaces is valid at this stage: the UI will
    route that user to first-workspace onboarding.
    """
    user = authenticate_user(email, password)
    businesses = list_user_businesses(user.id)

    return {
        "user_id": user.id,
        "email": user.email,
        "businesses": businesses,
    }
