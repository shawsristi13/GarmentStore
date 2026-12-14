import hashlib
import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from database.db import SessionLocal
from database.identity_models import (
    User,
    EmailVerificationToken,
)

from services.owner_bootstrap import (
    INITIAL_OWNER_EMAIL,
    assign_initial_owner_in_session,
    OwnerBootstrapError,
)


TOKEN_EXPIRY_MINUTES = 30


def generate_verification_token(user_id):
    """
    Generate a secure verification token.

    Only the SHA-256 hash is stored in the database.
    The raw token is returned for email delivery.
    """

    raw_token = secrets.token_urlsafe(32)

    token_hash = hashlib.sha256(
        raw_token.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc)

    expires_at = now + timedelta(
        minutes=TOKEN_EXPIRY_MINUTES
    )

    with SessionLocal() as session:
        with session.begin():

            user = session.scalar(
                select(User)
                .where(User.id == user_id)
                .with_for_update()
            )

            if user is None:
                raise ValueError("User account not found.")

            if user.email_verified_at is not None:
                raise ValueError("Email is already verified.")

            session.execute(
                update(EmailVerificationToken)
                .where(
                    EmailVerificationToken.user_id == user_id,
                    EmailVerificationToken.used_at.is_(None),
                )
                .values(used_at=now)
            )

            token = EmailVerificationToken(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
            )

            session.add(token)

    return raw_token


def verify_email_token(raw_token):
    """
    Verify an email token.

    Tokens are:
    - Single-use.
    - SHA-256 hashed in storage.
    - Valid for 30 minutes.

    For the initial platform owner, email verification
    and VASTRAYA owner membership creation occur in
    the same database transaction.
    """

    if not isinstance(raw_token, str) or not raw_token:
        return False

    token_hash = hashlib.sha256(
        raw_token.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc)

    try:
        with SessionLocal() as session:
            with session.begin():

                token = session.scalar(
                    select(EmailVerificationToken)
                    .where(
                        EmailVerificationToken.token_hash == token_hash,
                        EmailVerificationToken.used_at.is_(None),
                        EmailVerificationToken.expires_at > now,
                    )
                    .with_for_update()
                )

                if token is None:
                    return False

                user = session.scalar(
                    select(User)
                    .where(User.id == token.user_id)
                    .with_for_update()
                )

                if (
                    user is None
                    or not user.is_active
                    or user.email_verified_at is not None
                ):
                    return False

                user.email_verified_at = now
                token.used_at = now

                # Initial platform owner assignment.
                if user.email.lower() == INITIAL_OWNER_EMAIL:
                    assign_initial_owner_in_session(
                        session,
                        user,
                    )

        return True

    except (IntegrityError, OwnerBootstrapError):
        return False