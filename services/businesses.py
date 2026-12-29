"""Business workspace creation and membership operations."""

import re
import unicodedata
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.db import SessionLocal
from database.identity_models import User, Business, BusinessMembership


class BusinessServiceError(Exception):
    """Raised when a business workspace operation fails."""


def _slug_base(name: str) -> str:
    """Create a conservative URL-safe slug from a business name."""
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise BusinessServiceError(
            "Business name must contain at least one English letter or number."
        )
    return slug[:90].rstrip("-") or "business"


def _unique_slug(session, base: str) -> str:
    """Return an available slug while holding a transaction-scoped lock."""
    lock_key = f"vyntora:business-slug:{base}"
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": lock_key},
    )

    candidate = base
    suffix = 2
    while session.scalar(select(Business.id).where(Business.slug == candidate)):
        candidate = f"{base[: max(1, 99 - len(str(suffix)))]}-{suffix}"
        suffix += 1
    return candidate


def create_business_for_user(
    user_id: UUID,
    name: str,
    business_type: str = "general",
    currency: str = "INR",
    timezone: str = "Asia/Kolkata",
) -> dict:
    """Create a trial workspace and its owner membership atomically.

    The user must already exist, be active, and have a verified email.
    The function intentionally returns plain data, not detached ORM objects.
    """
    if not isinstance(user_id, UUID):
        raise BusinessServiceError("Invalid user account.")

    if not isinstance(name, str) or not name.strip():
        raise BusinessServiceError("Enter a business name.")
    name = name.strip()
    if len(name) > 150:
        raise BusinessServiceError("Business name must be 150 characters or fewer.")

    if not isinstance(business_type, str) or not business_type.strip():
        raise BusinessServiceError("Select a valid business type.")
    business_type = business_type.strip().lower()
    if len(business_type) > 50:
        raise BusinessServiceError("Business type must be 50 characters or fewer.")

    currency = currency.strip().upper() if isinstance(currency, str) else ""
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise BusinessServiceError("Currency must be a valid three-letter code, such as INR.")

    timezone = timezone.strip() if isinstance(timezone, str) else ""
    if not timezone or len(timezone) > 50:
        raise BusinessServiceError("Enter a valid timezone.")

    base_slug = _slug_base(name)

    try:
        with SessionLocal() as session:
            with session.begin():
                user = session.scalar(
                    select(User)
                    .where(
                        User.id == user_id,
                        User.is_active.is_(True),
                        User.email_verified_at.is_not(None),
                    )
                    .with_for_update()
                )
                if user is None:
                    raise BusinessServiceError(
                        "An active, email-verified account is required to create a business."
                    )

                slug = _unique_slug(session, base_slug)
                business = Business(
                    name=name,
                    slug=slug,
                    business_type=business_type,
                    status="trial",
                    currency=currency,
                    timezone=timezone,
                )
                session.add(business)
                session.flush()

                membership = BusinessMembership(
                    business_id=business.id,
                    user_id=user.id,
                    role="owner",
                    status="active",
                )
                session.add(membership)
                session.flush()

                result = {
                    "business_id": business.id,
                    "business_name": business.name,
                    "business_slug": business.slug,
                    "business_type": business.business_type,
                    "currency": business.currency,
                    "timezone": business.timezone,
                    "role": membership.role,
                    "status": business.status,
                }

        return result

    except BusinessServiceError:
        raise
    except IntegrityError as error:
        raise BusinessServiceError(
            "The workspace could not be created because of a conflicting record. Please try again."
        ) from error
    except SQLAlchemyError as error:
        raise BusinessServiceError(
            "A database error occurred while creating the workspace."
        ) from error
