"""Responsive styling helpers for VYNTORA's Streamlit interface."""

import streamlit as st


def inject_mobile_styles() -> None:
    """Apply responsive styling to VYNTORA's Streamlit interface."""

    st.markdown(
        """
        <style>

        /* ==========================================
           GLOBAL LAYOUT
        ========================================== */

        *,
        *::before,
        *::after {
            box-sizing: border-box;
        }

        html,
        body,
        [data-testid="stApp"],
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"] {
            width: 100% !important;
            max-width: 100% !important;
        }


        /* ==========================================
           MOBILE RESPONSIVENESS
        ========================================== */

        @media screen and (max-width: 768px) {

            /* Main content container */

            [data-testid="stAppViewBlockContainer"],
            [data-testid="stMainBlockContainer"],
            .main .block-container {
                width: 100% !important;
                max-width: 100% !important;
                margin-left: 0 !important;
                margin-right: 0 !important;
                padding: 1.5rem 0.85rem 2.5rem !important;
                box-sizing: border-box !important;
                overflow-x: hidden !important;
            }

            [data-testid="stMain"] {
                width: 100% !important;
                max-width: 100% !important;
                overflow-x: hidden !important;
            }


            /* ======================================
               HIDE SIDEBAR TOGGLE ON MOBILE
            ====================================== */

            [data-testid="collapsedControl"],
            [data-testid="stSidebarCollapseButton"],
            [data-testid="stSidebarCollapsedControl"],
            button[kind="header"] {
                display: none !important;
                visibility: hidden !important;
                pointer-events: none !important;
            }


            /* ======================================
               HEADING POSITION AND CLIPPING
            ====================================== */

            [data-testid="stHeading"] {
                display: block !important;
                width: 100% !important;
                height: auto !important;
                min-height: 0 !important;
                overflow: visible !important;
                padding-top: 0.5rem !important;
                margin-top: 0.5rem !important;
            }

            [data-testid="stHeading"] h1,
            [data-testid="stHeading"] h2,
            [data-testid="stHeading"] h3 {
                display: block !important;
                width: 100% !important;
                max-width: 100% !important;
                height: auto !important;
                min-height: fit-content !important;
                overflow: visible !important;
                line-height: 1.5 !important;
                padding-top: 0.2rem !important;
                padding-bottom: 0.2rem !important;
                margin-top: 0.5rem !important;
                margin-bottom: 0.75rem !important;
                overflow-wrap: anywhere !important;
            }

            h1 {
                font-size: clamp(1.55rem, 6vw, 2rem) !important;
            }

            h2 {
                font-size: clamp(1.3rem, 5vw, 1.65rem) !important;
            }

            h3 {
                font-size: clamp(1.1rem, 4.5vw, 1.35rem) !important;
            }


            /* ======================================
               DEFAULT RESPONSIVE COLUMNS
            ====================================== */

            [data-testid="stHorizontalBlock"] {
                display: flex !important;
                flex-direction: column !important;
                flex-wrap: nowrap !important;
                gap: 0.7rem !important;
                align-items: stretch !important;
                width: 100% !important;
                max-width: 100% !important;
                margin-left: 0 !important;
                margin-right: 0 !important;
            }

            [data-testid="stHorizontalBlock"] > [data-testid="column"] {
                width: 100% !important;
                min-width: 0 !important;
                max-width: 100% !important;
                flex: 1 1 100% !important;
                padding-left: 0 !important;
                padding-right: 0 !important;
                box-sizing: border-box !important;
            }


            /* ======================================
               DASHBOARD NAVIGATION GRID
               
               Uses the navigation container itself
               as a two-column CSS grid.
            ====================================== */

            .st-key-mobile_navigation {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                grid-auto-flow: row !important;
                gap: 10px !important;
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
                margin: 0 !important;
                padding: 0 !important;
                box-sizing: border-box !important;
                align-items: stretch !important;
            }

            .st-key-mobile_navigation > div {
                display: block !important;
                width: 100% !important;
                min-width: 0 !important;
                max-width: 100% !important;
                margin: 0 !important;
                padding: 0 !important;
                box-sizing: border-box !important;
            }

            .st-key-mobile_navigation [data-testid="stVerticalBlock"] {
                display: contents !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] {
                display: block !important;
                width: 100% !important;
                min-width: 0 !important;
                max-width: 100% !important;
                min-height: 48px !important;
                margin: 0 !important;
                padding: 0 !important;
                box-sizing: border-box !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] a {
                display: flex !important;
                align-items: center !important;
                justify-content: center !important;
                width: 100% !important;
                min-width: 0 !important;
                min-height: 48px !important;
                max-width: 100% !important;
                padding: 8px 5px !important;
                margin: 0 !important;
                text-align: center !important;
                white-space: normal !important;
                overflow-wrap: anywhere !important;
                box-sizing: border-box !important;
                border-radius: 8px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] p {
                font-size: 0.85rem !important;
                line-height: 1.2 !important;
                margin: 0 !important;
                overflow-wrap: anywhere !important;
            }


            /* ======================================
               BUTTONS
            ====================================== */

            div[data-testid="stButton"] > button,
            div[data-testid="stDownloadButton"] > button,
            div[data-testid="stForm"] button {
                width: 100% !important;
                min-height: 44px !important;
                white-space: normal !important;
                overflow-wrap: anywhere !important;
            }


            /* ======================================
               INPUT FIELDS
            ====================================== */

            input,
            textarea,
            [data-baseweb="select"] > div,
            [data-testid="stDateInput"] input,
            [data-testid="stTimeInput"] input {
                max-width: 100% !important;
                font-size: 16px !important;
            }

            textarea {
                min-height: 96px !important;
            }


            /* ======================================
               DATA TABLES
            ====================================== */

            [data-testid="stDataFrame"],
            [data-testid="stTable"] {
                width: 100% !important;
                max-width: 100% !important;
                overflow-x: auto !important;
            }

            [data-testid="stDataFrame"] iframe {
                max-width: 100% !important;
            }


            /* ======================================
               TABS
            ====================================== */

            [data-testid="stTabs"] [role="tablist"] {
                max-width: 100% !important;
                overflow-x: auto !important;
                flex-wrap: nowrap !important;
                scrollbar-width: thin;
            }

            [data-testid="stTabs"] [role="tab"] {
                flex: 0 0 auto !important;
                min-height: 44px !important;
                white-space: nowrap !important;
            }


            /* ======================================
               SIDEBAR CONTENT
            ====================================== */

            [data-testid="stSidebarContent"] {
                padding-left: 0.8rem !important;
                padding-right: 0.8rem !important;
            }


            /* ======================================
               TEXT AND CONTENT
            ====================================== */

            [data-testid="stCaptionContainer"],
            [data-testid="stMarkdownContainer"],
            [data-testid="stAlert"] {
                overflow-wrap: anywhere !important;
                word-break: normal !important;
                max-width: 100% !important;
            }

            [data-testid="stExpander"] {
                max-width: 100% !important;
            }


            /* ======================================
               METRIC CARDS
            ====================================== */

            [data-testid="stMetric"] {
                min-width: 0 !important;
                max-width: 100% !important;
                padding: 0.2rem 0 !important;
            }

            [data-testid="stMetricValue"] {
                overflow-wrap: anywhere !important;
            }
        }


        /* ==========================================
           SMALL MOBILE SCREENS
        ========================================== */

        @media screen and (max-width: 420px) {

            [data-testid="stAppViewBlockContainer"],
            [data-testid="stMainBlockContainer"],
            .main .block-container {
                padding-left: 0.65rem !important;
                padding-right: 0.65rem !important;
            }

            [data-testid="stMetricValue"] {
                font-size: 1.55rem !important;
            }

            h1 {
                font-size: 1.5rem !important;
            }

            .st-key-mobile_navigation {
                gap: 8px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] a {
                min-height: 46px !important;
                padding: 6px 3px !important;
            }
        }

        </style>
        """,
        unsafe_allow_html=True,
    )