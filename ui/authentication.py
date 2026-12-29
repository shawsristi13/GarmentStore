from uuid import UUID

import streamlit as st

from services.auth import AuthenticationError
from services.login import LoginError, login_user, list_user_businesses
from services.registration import (
    register_and_send_verification,
    resend_verification_email,
)
from services.email_verification import verify_email_token
from services.businesses import (
    BusinessServiceError,
    create_business_for_user,
)
from services.session_context import (
    set_authenticated_user,
    set_authenticated_session,
    get_current_user,
    require_business_membership,
    AuthenticationRequired,
    BusinessAccessDenied,
    logout,
)


BUSINESS_TYPES = {
    "Retail": "retail",
    "Wholesale": "wholesale",
    "Services": "services",
    "General / Other": "general",
}


def process_verification_token() -> bool:
    """Process a one-time email-verification token from the URL."""
    token = st.query_params.get("verify")
    if not token:
        return False

    st.title("VYNTORA Email Verification")
    if verify_email_token(token):
        st.success("Your email has been verified successfully.")
        st.info(
            "You can now sign in. If this account has no business workspace, "
            "VYNTORA will guide you through creating one."
        )
    else:
        st.error(
            "This verification link is invalid, expired, or has already been used."
        )

    if st.button("Continue to Login", key="vyntora_verification_continue"):
        st.query_params.clear()
        st.rerun()
    return True


def render_login() -> None:
    """Render the public VYNTORA login screen."""
    st.title("VYNTORA")
    st.caption("Business Management Platform")
    st.subheader("Welcome back")

    with st.form("vyntora_login_form"):
        email = st.text_input("Email address")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button(
            "Sign in",
            use_container_width=True,
        )

    if submitted:
        try:
            result = login_user(email, password)
            businesses = result["businesses"]
            set_authenticated_user(result["user_id"])

            # Preserve the fast path for accounts with exactly one workspace.
            if len(businesses) == 1:
                set_authenticated_session(
                    result["user_id"],
                    businesses[0]["business_id"],
                )
            st.rerun()

        except (AuthenticationError, LoginError) as error:
            st.error(str(error))
        except Exception:
            st.error("Login failed. Please try again later.")

    if st.button("Create an account", use_container_width=True):
        st.session_state["vyntora_show_registration"] = True
        st.rerun()


def render_registration() -> None:
    """Render public account registration."""
    st.title("Create your VYNTORA account")
    st.caption("Register first, then verify your email address.")

    with st.form("vyntora_registration_form"):
        email = st.text_input("Email address")
        password = st.text_input("Password", type="password")
        confirm_password = st.text_input("Confirm password", type="password")
        submitted = st.form_submit_button(
            "Create account",
            use_container_width=True,
        )

    if submitted:
        if password != confirm_password:
            st.error("Passwords do not match.")
        else:
            try:
                result = register_and_send_verification(email, password)
                if result.get("email_sent"):
                    st.success(result["message"])
                    st.session_state.pop("vyntora_show_registration", None)
                else:
                    st.warning(result["message"])
            except Exception as error:
                st.error(str(error))

    if st.button("Back to Login", key="vyntora_registration_back"):
        st.session_state.pop("vyntora_show_registration", None)
        st.rerun()


def render_resend_verification() -> None:
    """Render the verification-email resend form."""
    with st.expander("Didn't receive your verification email?"):
        with st.form("vyntora_resend_form"):
            email = st.text_input("Email address", key="vyntora_resend_email")
            submitted = st.form_submit_button("Resend verification")

        if submitted:
            resend_verification_email(email)
            st.success(
                "If an eligible unverified account exists, "
                "a verification email will be sent."
            )


def _render_first_business_onboarding(user) -> None:
    """Ask a verified user with no memberships to create their first workspace."""
    st.title("Set up your first business")
    st.write(
        "Your account is ready. Create a business workspace to start managing its operations."
    )

    with st.form("vyntora_first_business_form"):
        business_name = st.text_input("Business name", max_chars=150)
        business_type_label = st.selectbox(
            "Business type",
            options=list(BUSINESS_TYPES),
        )
        submitted = st.form_submit_button(
            "Create business workspace",
            use_container_width=True,
        )

    if submitted:
        try:
            created = create_business_for_user(
                user_id=user.id,
                name=business_name,
                business_type=BUSINESS_TYPES[business_type_label],
                currency="INR",
                timezone="Asia/Kolkata",
            )
            set_authenticated_session(user.id, created["business_id"])
            st.success(f"Workspace '{created['business_name']}' created.")
            st.rerun()
        except BusinessServiceError as error:
            st.error(str(error))
        except Exception:
            st.error(
                "The workspace could not be created. Please try again."
            )

    if st.button("Log out", key="vyntora_onboarding_logout"):
        logout()


def _render_workspace_selection(user, businesses: list[dict]) -> None:
    """Let a user choose one of their active business workspaces."""
    st.title("Choose a business workspace")
    st.write("Select which business you want to open.")

    business_by_id = {
        str(item["business_id"]): item
        for item in businesses
    }
    business_ids = list(business_by_id)

    with st.form("vyntora_workspace_selection_form"):
        selected_id = st.selectbox(
            "Business workspace",
            options=business_ids,
            format_func=lambda value: (
                f"{business_by_id[value]['business_name']} "
                f"({business_by_id[value]['role'].title()})"
            ),
        )
        submitted = st.form_submit_button(
            "Open workspace",
            use_container_width=True,
        )

    if submitted:
        set_authenticated_session(user.id, UUID(selected_id))
        st.rerun()

    if st.button("Log out", key="vyntora_workspace_logout"):
        logout()


def render_workspace_switcher(membership) -> None:
    """Render a dashboard-sidebar control when the user has multiple workspaces."""
    businesses = list_user_businesses(membership.user.id)
    if len(businesses) < 2:
        return

    current_id = str(membership.business.id)
    by_id = {str(item["business_id"]): item for item in businesses}
    options = list(by_id)
    current_index = options.index(current_id) if current_id in options else 0

    st.divider()
    selected_id = st.selectbox(
        "Switch business workspace",
        options=options,
        index=current_index,
        format_func=lambda value: by_id[value]["business_name"],
        key="vyntora_dashboard_workspace_select",
    )
    if st.button(
        "Switch workspace",
        use_container_width=True,
        disabled=(selected_id == current_id),
        key="vyntora_dashboard_workspace_switch",
    ):
        set_authenticated_session(membership.user.id, UUID(selected_id))
        st.rerun()


def render_authentication():
    """Route unauthenticated users, onboarding, workspace selection, and app access."""
    if process_verification_token():
        return None

    try:
        user = get_current_user()
    except AuthenticationRequired:
        if st.session_state.get("vyntora_show_registration"):
            render_registration()
        else:
            render_login()
            render_resend_verification()
        return None

    businesses = list_user_businesses(user.id)
    if not businesses:
        _render_first_business_onboarding(user)
        return None

    try:
        return require_business_membership()
    except BusinessAccessDenied:
        if len(businesses) == 1:
            set_authenticated_session(user.id, businesses[0]["business_id"])
            return require_business_membership()
        _render_workspace_selection(user, businesses)
        return None
