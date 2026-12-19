
import os
import smtplib

import streamlit as st

from email.message import EmailMessage
from urllib.parse import urlsplit


def get_setting(name, default=None):
    """Read Streamlit Secrets first, then environment variables."""

    try:
        value = st.secrets.get(name)

        if value is not None and str(value).strip():
            return value

    except Exception:
        pass

    return os.getenv(name, default)


def send_verification_email(
    recipient_email: str,
    verification_url: str,
) -> bool:

    smtp_host = get_setting("SMTP_HOST")
    smtp_port = int(get_setting("SMTP_PORT", "587"))
    smtp_username = get_setting("SMTP_USERNAME")
    smtp_password = get_setting("SMTP_PASSWORD")
    sender_email = get_setting("SMTP_FROM_EMAIL")

    required_settings = [
        smtp_host,
        smtp_username,
        smtp_password,
        sender_email,
    ]

    if not all(required_settings):
        raise RuntimeError("Email service is not configured.")

    parsed = urlsplit(verification_url)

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
        raise ValueError(
            "Verification URL must use HTTPS in production."
        )

    message = EmailMessage()

    message["Subject"] = "Verify your VYNTORA account"
    message["From"] = sender_email
    message["To"] = recipient_email

    message.set_content(
        f"""
Welcome to VYNTORA!

Please verify your email address using the link below:

{verification_url}

This verification link expires in 30 minutes.

If you did not create this account, you can ignore this email.

VYNTORA Team
"""
    )

    with smtplib.SMTP(
        smtp_host,
        smtp_port,
        timeout=20,
    ) as server:

        server.ehlo()
        server.starttls()
        server.ehlo()

        server.login(
            smtp_username,
            smtp_password,
        )

        server.send_message(message)

    return True
