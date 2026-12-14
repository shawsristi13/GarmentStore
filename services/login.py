from sqlalchemy import select

from database.db import SessionLocal
from database.identity_models import (
    Business,
    BusinessMembership,
)
from services.auth import (
    authenticate_user,
    AuthenticationError,
)


class LoginError(Exception):
    """Raised when login or business selection fails."""


def login_user(email: str, password: str):
    """
    Authenticate a user and retrieve their active business memberships.

    Returns user information and accessible businesses.
    Does not establish a Streamlit session itself.
    """

    user = authenticate_user(email, password)

    with SessionLocal() as session:
        statement = (
            select(BusinessMembership, Business)
            .join(
                Business,
                Business.id == BusinessMembership.business_id,
            )
            .where(
                BusinessMembership.user_id == user.id,
                BusinessMembership.status == "active",
                Business.status.in_(["active", "trial"]),
            )
            .order_by(Business.name.asc())
        )

        results = session.execute(statement).all()

        businesses = [
            {
                "business_id": business.id,
                "business_name": business.name,
                "business_slug": business.slug,
                "business_type": business.business_type,
                "role": membership.role,
            }
            for membership, business in results
        ]

    if not businesses:
        raise LoginError(
            "Your account does not have access to an active business."
        )

    return {
        "user_id": user.id,
        "email": user.email,
        "businesses": businesses,
    }