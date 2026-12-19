
import os

import streamlit as st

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


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

def get_base_url() -> str:
    """
    Read VYNTORA_BASE_URL from Streamlit Secrets first.
    Fall back to local environment variables.
    """

    try:
        value = st.secrets.get("VYNTORA_BASE_URL")

        if value and str(value).strip():
            return str(value).strip()

    except Exception:
        pass

    return os.getenv(
        "VYNTORA_BASE_URL",
        "",
    ).strip()


# --------------------------------------------------
# VERIFICATION URL
# --------------------------------------------------

def build_verification_url(token: str) -> str:
    """
    Build a secure email verification URL.

    Local development:
        http://localhost:8501

    Production:
        https://your-vyntora-app.streamlit.app
    """

    base_url = get_base_url()

    if not base_url:
        raise RuntimeError(
            "VYNTORA_BASE_URL is not configured."
        )

    parsed = urlsplit(base_url)

    is_localhost = parsed.hostname in (
        "localhost",
        "127.0.0.1",
    )

    valid_scheme = (
        parsed.scheme == "https"
        or (
            parsed.scheme == "http"
            and is_localhost
        )
    )

    if (
        not valid_scheme
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise RuntimeError(
            "Use HTTPS in production. "
            "HTTP is permitted only for localhost development."
        )

    if parsed.query:
        raise RuntimeError(
            "VYNTORA_BASE_URL must not contain query parameters."
        )

    query = urlencode({
        "verify": token,
    })

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        parsed.path.rstrip("/"),
        query,
        "",
    ))


# --------------------------------------------------
# EMAIL VERIFICATION
# --------------------------------------------------

def _send_verification(
    user_id,
    email: str,
) -> None:
    """Generate and send an email verification link."""

    token = generate_verification_token(user_id)

    verification_url = build_verification_url(token)

    send_verification_email(
        recipient_email=email,
        verification_url=verification_url,
    )


# --------------------------------------------------
# REGISTRATION WORKFLOW
# --------------------------------------------------

def register_and_send_verification(
    email: str,
    password: str,
):
    """
    Register a new unverified user and send verification email.

    If email delivery fails, the account remains unverified.
    The user can request another verification email.
    """

    # Validate configuration before creating the account.
    if not get_base_url():
        raise RegistrationWorkflowError(
            "Registration is temporarily unavailable."
        )

    try:

        email = normalize_email(email)

        # Validate the URL before creating the user.
        build_verification_url(
            "configuration-check"
        )

        user = register_user(
            email,
            password,
        )

    except (
        ValueError,
        RegistrationError,
    ) as error:

        raise RegistrationWorkflowError(
            str(error)
        ) from error

    except RuntimeError as error:

        raise RegistrationWorkflowError(
            "Registration configuration is invalid."
        ) from error

    try:

        _send_verification(
            user.id,
            user.email,
        )

        return {
            "success": True,
            "account_created": True,
            "email_sent": True,
            "message": (
                "Account created. "
                "Check your email to verify it."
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


# --------------------------------------------------
# RESEND VERIFICATION EMAIL
# --------------------------------------------------

def resend_verification_email(
    email: str,
):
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
            select(User).where(
                User.email == email
            )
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

        _send_verification(
            user_id,
            recipient_email,
        )

    except Exception:

        # Do not expose account or SMTP details.
        pass

    return generic_response
