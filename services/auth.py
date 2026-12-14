from datetime import datetime, timezone

from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database.db import SessionLocal
from database.identity_models import User


# Password hashing configuration
password_hasher = PasswordHasher()


class AuthenticationError(Exception):
    """Raised when authentication fails."""


class RegistrationError(Exception):
    """Raised when user registration fails."""


def normalize_email(email: str) -> str:
    """Normalize an email address before storing or searching."""

    if not isinstance(email, str):
        raise ValueError("A valid email address is required.")

    email = email.strip().lower()

    if not email or len(email) > 320 or "@" not in email:
        raise ValueError("Enter a valid email address.")

    return email


def validate_password(password: str) -> None:
    """Apply basic password-strength requirements."""

    if not isinstance(password, str):
        raise ValueError("Password must be text.")

    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")

    if len(password.encode("utf-8")) > 1024:
        raise ValueError("Password is too long.")


def register_user(email: str, password: str) -> User:
    """
    Register a new user.

    The account remains unverified until email verification
    is implemented.
    """

    email = normalize_email(email)
    validate_password(password)

    password_hash = password_hasher.hash(password)

    with SessionLocal() as session:
        existing_user = session.scalar(
            select(User).where(User.email == email)
        )

        if existing_user:
            raise RegistrationError(
                "An account with this email already exists."
            )

        user = User(
            email=email,
            password_hash=password_hash,
            is_active=True,
        )

        try:
            session.add(user)
            session.commit()
            session.refresh(user)

            return user

        except IntegrityError:
            session.rollback()
            raise RegistrationError(
                "An account with this email already exists."
            )


def authenticate_user(email: str, password: str):
    """
    Verify user credentials.

    Only active and email-verified accounts can log in.
    Returns the User object on success.
    """

    try:
        email = normalize_email(email)
    except ValueError:
        raise AuthenticationError("Invalid email or password.")

    if not isinstance(password, str):
        raise AuthenticationError("Invalid email or password.")

    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(User.email == email)
        )

        if user is None:
            raise AuthenticationError("Invalid email or password.")

        try:
            password_hasher.verify(
                user.password_hash,
                password,
            )
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            raise AuthenticationError("Invalid email or password.")

        if not user.is_active:
            raise AuthenticationError("Invalid email or password.")

        if user.email_verified_at is None:
            raise AuthenticationError(
                "Please verify your email before logging in."
            )

        if password_hasher.check_needs_rehash(user.password_hash):
            user.password_hash = password_hasher.hash(password)
            session.commit()

        session.expunge(user)

        return user