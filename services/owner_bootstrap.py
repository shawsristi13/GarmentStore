from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database.db import SessionLocal
from database.identity_models import (
    User,
    Business,
    BusinessMembership,
)


INITIAL_OWNER_EMAIL = "sristi2work@gmail.com"
INITIAL_BUSINESS_SLUG = "vastraya"


class OwnerBootstrapError(Exception):
    """Raised when initial owner setup fails."""


def assign_initial_owner_in_session(session, user):
    """
    Assign initial VASTRAYA ownership inside an existing
    database transaction.

    The caller is responsible for committing the transaction.
    """

    if user.email.lower() != INITIAL_OWNER_EMAIL:
        raise OwnerBootstrapError(
            "This account is not eligible for initial ownership."
        )

    if not user.is_active:
        raise OwnerBootstrapError("User account is inactive.")

    if user.email_verified_at is None:
        raise OwnerBootstrapError("Email verification is required.")

    business = session.scalar(
        select(Business)
        .where(Business.slug == INITIAL_BUSINESS_SLUG)
        .with_for_update()
    )

    if business is None or business.status != "active":
        raise OwnerBootstrapError("VASTRAYA is unavailable.")

    existing_owner = session.scalar(
        select(BusinessMembership)
        .where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.role == "owner",
            BusinessMembership.status == "active",
        )
        .with_for_update()
    )

    if existing_owner is not None:
        if existing_owner.user_id == user.id:
            return existing_owner

        raise OwnerBootstrapError(
            "VASTRAYA already has an active owner."
        )

    existing_membership = session.scalar(
        select(BusinessMembership)
        .where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == user.id,
        )
        .with_for_update()
    )

    if existing_membership is not None:
        raise OwnerBootstrapError(
            "This user already has a VASTRAYA membership."
        )

    membership = BusinessMembership(
        business_id=business.id,
        user_id=user.id,
        role="owner",
        status="active",
    )

    session.add(membership)

    return membership


def assign_initial_owner(user_id):
    """Assign initial ownership using an independent transaction."""

    try:
        with SessionLocal() as session:
            with session.begin():
                user = session.scalar(
                    select(User)
                    .where(User.id == user_id)
                    .with_for_update()
                )

                if user is None:
                    raise OwnerBootstrapError(
                        "User account not found."
                    )

                assign_initial_owner_in_session(session, user)

        return True

    except IntegrityError as error:
        raise OwnerBootstrapError(
            "Owner membership could not be created safely."
        ) from error