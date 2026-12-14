import os
import smtplib

from email.message import EmailMessage


def send_verification_email(
    recipient_email: str,
    verification_url: str,
) -> bool:
    """
    Send an email verification link using SMTP.

    SMTP credentials must come from environment variables.
    """

    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_username = os.getenv("SMTP_USERNAME")
    smtp_password = os.getenv("SMTP_PASSWORD")
    sender_email = os.getenv("SMTP_FROM_EMAIL")

    required_settings = [
        smtp_host,
        smtp_username,
        smtp_password,
        sender_email,
    ]

    if not all(required_settings):
        raise RuntimeError(
            "Email service is not configured."
        )

    if not verification_url.startswith("https://"):
        raise ValueError(
            "Verification URL must use HTTPS."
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

    with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()

        server.login(smtp_username, smtp_password)

        server.send_message(message)

    return True