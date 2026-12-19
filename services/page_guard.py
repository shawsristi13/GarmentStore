import streamlit as st

from services.session_context import (
    require_business_membership,
    AuthenticationRequired,
    BusinessAccessDenied,
)


def require_page_context():
    """
    Protect a Streamlit business page.

    Returns the authenticated membership context.
    Stops execution if authentication or membership fails.
    """

    try:
        return require_business_membership()

    except (AuthenticationRequired, BusinessAccessDenied):
        st.error("Your session is invalid or you lack business access.")
        st.info("Return to the main application and log in.")
        st.stop()