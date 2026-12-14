import os
import smtplib

from urllib.parse import urlencode, urlsplit, urlunsplit

from sqlalchemy import select

from database.db import SessionLocal
from database.identity_models import User

from services.auth import (
    register_user,
    normalize_email,
    RegistrationError,
)

from services.email_verification import (
    generate_verification_token,
)

from services.email_sender import send_verification_email


class RegistrationWorkflowError(Exception):
    """Raised when registration workflow fails."""


def build_verification_url(token: str) -> str:
    """Build a secure HTTPS verification URL."""

    base_url = os.getenv("VYNTORA_BASE_URL", "").strip()

    if not base_url:
        raise RuntimeError("VYNTORA_BASE_URL is not configured.")

    parsed = urlsplit(base_url)

    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise RuntimeError("A valid HTTPS application URL is required.")

    query = urlencode({"verify": token})

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        parsed.path.rstrip("/"),
        query,
        "",
    ))


def _send_verification(user_id, email: str) -> None:
    """Generate and send a verification email."""

    token = generate_verification_token(user_id)
    verification_url = build_verification_url(token)

    send_verification_email(
        recipient_email=email,
        verification_url=verification_url,
    )


def register_and_send_verification(email: str, password: str):
    """
    Register a new unverified user and send verification email.

    If email delivery fails, the account remains unverified.
    The user can request another verification email.
    """

    # Validate configuration before creating the account.
    if not os.getenv("VYNTORA_BASE_URL", "").strip():
        raise RegistrationWorkflowError(
            "Registration is temporarily unavailable."
        )

    try:
        email = normalize_email(email)

        # Validate the URL before creating the user.
        build_verification_url("configuration-check")

        user = register_user(email, password)

    except (ValueError, RegistrationError) as error:
        raise RegistrationWorkflowError(str(error)) from error

    try:
        _send_verification(user.id, user.email)

        return {
            "success": True,
            "account_created": True,
            "email_sent": True,
            "message": (
                "Account created. Check your email to verify it."
            ),
        }

    except Exception:
        return {
            "success": True,
            "account_created": True,
            "email_sent": False,
            "message": (
                "Your account was created, but the verification "
                "email could not be sent. Please request a new "
                "verification email."
            ),
        }


def resend_verification_email(email: str):
    """
    Resend verification email for an existing unverified account.

    Returns a generic response to avoid revealing whether an
    email address has an account.
    """

    generic_response = {
        "success": True,
        "message": (
            "If an eligible unverified account exists, "
            "a verification email will be sent."
        ),
    }

    try:
        email = normalize_email(email)
    except ValueError:
        return generic_response

    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(User.email == email)
        )

        if (
            user is None
            or not user.is_active
            or user.email_verified_at is not None
        ):
            return generic_response

        user_id = user.id
        recipient_email = user.email

    try:
        _send_verification(user_id, recipient_email)
    except Exception:
        # Do not expose account or SMTP details.
        pass

    return generic_response