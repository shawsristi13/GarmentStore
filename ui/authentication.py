
import streamlit as st
from sqlalchemy import select

from database.db import SessionLocal
from database.identity_models import Business, BusinessMembership

from services.auth import AuthenticationError
from services.login import login_user, LoginError
from services.registration import (
    register_and_send_verification,
    resend_verification_email,
)
from services.email_verification import verify_email_token
from services.owner_bootstrap import (
    INITIAL_OWNER_EMAIL,
    INITIAL_BUSINESS_SLUG,
)
from services.session_context import (
    set_authenticated_session,
    get_current_user,
    require_business_membership,
    AuthenticationRequired,
    BusinessAccessDenied,
)


def initial_owner_setup_available():
    """Check whether VASTRAYA still needs its initial owner."""

    with SessionLocal() as session:
        business = session.scalar(
            select(Business).where(
                Business.slug == INITIAL_BUSINESS_SLUG
            )
        )

        if business is None or business.status != "active":
            return False

        owner = session.scalar(
            select(BusinessMembership).where(
                BusinessMembership.business_id == business.id,
                BusinessMembership.role == "owner",
                BusinessMembership.status == "active",
            )
        )

        return owner is None


def process_verification_token():
    """Verify an email token supplied through the URL."""

    token = st.query_params.get("verify")

    if not token:
        return False

    st.title("VYNTORA Email Verification")

    if verify_email_token(token):
        st.success(
            "Email verified successfully. "
            "Your account can now access VASTRAYA."
        )
    else:
        st.error(
            "This verification link is invalid, expired, "
            "or has already been used."
        )

    if st.button("Continue to Login"):
        st.query_params.clear()
        st.rerun()

    return True


def render_login():
    """Render the VYNTORA login screen."""

    st.title("VYNTORA")
    st.caption("Business Management Platform")
    st.subheader("Welcome back")

    with st.form("vyntora_login_form"):
        email = st.text_input("Email address")
        password = st.text_input(
            "Password",
            type="password",
        )

        submitted = st.form_submit_button(
            "Sign in",
            use_container_width=True,
        )

    if submitted:
        try:
            result = login_user(email, password)

            businesses = result["businesses"]

            if len(businesses) == 1:
                selected = businesses[0]
            else:
                selected = None

            if selected is None:
                st.error(
                    "Multiple-business selection is not "
                    "implemented yet. Contact support."
                )
                return False

            set_authenticated_session(
                result["user_id"],
                selected["business_id"],
            )

            st.rerun()

        except (AuthenticationError, LoginError) as error:
            st.error(str(error))

        except Exception:
            st.error(
                "Login failed. Please try again later."
            )

    if initial_owner_setup_available():
        st.divider()
        st.subheader("First-time owner setup")

        if st.button(
            "Create VYNTORA Owner Account",
            use_container_width=True,
        ):
            st.session_state["vyntora_show_registration"] = True
            st.rerun()

    return False


def render_registration():
    """Render restricted initial owner registration."""

    if not initial_owner_setup_available():
        st.error(
            "Initial owner registration is no longer available."
        )
        st.session_state.pop("vyntora_show_registration", None)
        return

    st.title("Create VYNTORA Owner Account")

    st.info(
        f"Initial registration is restricted to "
        f"{INITIAL_OWNER_EMAIL}."
    )

    with st.form("vyntora_registration_form"):
        email = st.text_input(
            "Owner email",
            value=INITIAL_OWNER_EMAIL,
        )

        password = st.text_input(
            "Password",
            type="password",
        )

        confirm_password = st.text_input(
            "Confirm password",
            type="password",
        )

        submitted = st.form_submit_button(
            "Create account",
            use_container_width=True,
        )

    if submitted:
        if email.strip().lower() != INITIAL_OWNER_EMAIL:
            st.error("This email is not eligible for initial ownership.")
            return

        if password != confirm_password:
            st.error("Passwords do not match.")
            return

        try:
            result = register_and_send_verification(
                email,
                password,
            )

            if result["email_sent"]:
                st.success(result["message"])
                st.session_state.pop(
                    "vyntora_show_registration",
                    None,
                )
            else:
                st.warning(result["message"])

        except Exception as error:
            st.error(str(error))

    if st.button("Back to Login"):
        st.session_state.pop(
            "vyntora_show_registration",
            None,
        )
        st.rerun()


def render_resend_verification():
    """Allow users to request another verification email."""

    with st.expander("Didn't receive your verification email?"):
        with st.form("vyntora_resend_form"):
            email = st.text_input("Email address")
            submitted = st.form_submit_button("Resend verification")

        if submitted:
            resend_verification_email(email)
            st.success(
                "If an eligible unverified account exists, "
                "a verification email will be sent."
            )


def render_authentication():
    """Main authentication router."""

    if process_verification_token():
        return

    try:
        membership = require_business_membership()

        return membership

    except (AuthenticationRequired, BusinessAccessDenied):
        pass

    if st.session_state.get("vyntora_show_registration"):
        render_registration()
    else:
        render_login()
        render_resend_verification()

    return None
