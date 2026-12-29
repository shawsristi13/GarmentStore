"""Responsive styling for the VYNTORA application."""

import streamlit as st


def inject_mobile_styles() -> None:
    """Apply responsive desktop and mobile styling."""

    st.markdown(
        """
        <style>

        /* ==========================================
           GLOBAL BOX SIZING
        ========================================== */

        *,
        *::before,
        *::after {
            box-sizing: border-box;
        }


        /* ==========================================
           DASHBOARD NAVIGATION
           Two columns on desktop and mobile
        ========================================== */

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

            align-items: stretch !important;
            box-sizing: border-box !important;
        }

        .st-key-mobile_navigation > div {
            width: 100% !important;
            min-width: 0 !important;
            max-width: 100% !important;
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

            min-height: 50px !important;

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
            max-width: 100% !important;

            min-height: 50px !important;

            padding: 10px !important;
            margin: 0 !important;

            text-align: center !important;
            white-space: normal !important;
            overflow-wrap: anywhere !important;

            border: 1px solid rgba(128, 128, 128, 0.22) !important;
            border-radius: 10px !important;

            box-sizing: border-box !important;

            transition:
                background-color 0.15s ease,
                border-color 0.15s ease !important;
        }

        .st-key-mobile_navigation [data-testid="stPageLink"] a:hover {
            border-color: rgba(128, 128, 128, 0.65) !important;
            background-color: rgba(128, 128, 128, 0.10) !important;
        }

        .st-key-mobile_navigation [data-testid="stPageLink"] p {
            margin: 0 !important;
            text-align: center !important;
            font-size: 0.9rem !important;
            line-height: 1.3 !important;
        }


        /* ==========================================
           DESKTOP LAYOUT
        ========================================== */

        @media screen and (min-width: 769px) {

            .st-key-mobile_navigation {
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 10px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] a {
                min-height: 50px !important;
            }

        }


        /* ==========================================
           MOBILE LAYOUT
        ========================================== */

        @media screen and (max-width: 768px) {

            [data-testid="stAppViewBlockContainer"],
            [data-testid="stMainBlockContainer"],
            .main .block-container {

                width: 100% !important;
                max-width: 100% !important;

                padding: 1.2rem 0.8rem 2rem !important;

                margin-left: 0 !important;
                margin-right: 0 !important;

                overflow-x: hidden !important;
            }

            [data-testid="stMain"] {
                width: 100% !important;
                max-width: 100% !important;
                overflow-x: hidden !important;
            }


            /* Hide sidebar toggle on mobile only */

            [data-testid="collapsedControl"],
            [data-testid="stSidebarCollapseButton"],
            [data-testid="stSidebarCollapsedControl"] {

                display: none !important;
                visibility: hidden !important;
                pointer-events: none !important;
            }


            /* Responsive headings */

            h1 {
                font-size: clamp(1.5rem, 6vw, 2rem) !important;
                line-height: 1.35 !important;
            }

            h2 {
                font-size: clamp(1.25rem, 5vw, 1.6rem) !important;
                line-height: 1.4 !important;
            }

            h3 {
                font-size: clamp(1.05rem, 4.5vw, 1.3rem) !important;
                line-height: 1.4 !important;
            }

            [data-testid="stHeading"] {
                height: auto !important;
                min-height: 0 !important;
                overflow: visible !important;
            }


            /* Default Streamlit columns stack on mobile */

            [data-testid="stHorizontalBlock"] {
                display: flex !important;
                flex-direction: column !important;
                flex-wrap: nowrap !important;
                gap: 0.7rem !important;

                width: 100% !important;
                max-width: 100% !important;
            }

            [data-testid="stHorizontalBlock"] > [data-testid="column"] {
                width: 100% !important;
                min-width: 0 !important;
                max-width: 100% !important;

                flex: 1 1 100% !important;

                padding-left: 0 !important;
                padding-right: 0 !important;
            }


            /* Navigation remains two columns */

            .st-key-mobile_navigation {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 8px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] a {
                min-height: 48px !important;
                padding: 7px 4px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] p {
                font-size: 0.82rem !important;
            }


            /* Touch-friendly buttons */

            div[data-testid="stButton"] > button,
            div[data-testid="stDownloadButton"] > button,
            div[data-testid="stForm"] button {

                min-height: 44px !important;
                width: 100% !important;

                white-space: normal !important;
                overflow-wrap: anywhere !important;
            }


            /* Input fields */

            input,
            textarea,
            [data-baseweb="select"] > div {

                max-width: 100% !important;
                font-size: 16px !important;
            }


            /* Tables */

            [data-testid="stDataFrame"],
            [data-testid="stTable"] {

                width: 100% !important;
                max-width: 100% !important;
                overflow-x: auto !important;
            }


            /* Tabs */

            [data-testid="stTabs"] [role="tablist"] {

                max-width: 100% !important;
                overflow-x: auto !important;
                flex-wrap: nowrap !important;
            }

            [data-testid="stTabs"] [role="tab"] {
                flex: 0 0 auto !important;
                min-height: 44px !important;
                white-space: nowrap !important;
            }


            /* Text wrapping */

            [data-testid="stMarkdownContainer"],
            [data-testid="stCaptionContainer"],
            [data-testid="stAlert"] {

                max-width: 100% !important;
                overflow-wrap: anywhere !important;
            }


            /* Metrics */

            [data-testid="stMetric"] {
                min-width: 0 !important;
                max-width: 100% !important;
            }

            [data-testid="stMetricValue"] {
                overflow-wrap: anywhere !important;
            }

        }


        /* ==========================================
           EXTRA SMALL MOBILE SCREENS
        ========================================== */

        @media screen and (max-width: 380px) {

            .st-key-mobile_navigation {
                gap: 6px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] a {
                padding: 6px 2px !important;
                min-height: 46px !important;
            }

            .st-key-mobile_navigation [data-testid="stPageLink"] p {
                font-size: 0.76rem !important;
            }

        }

        </style>
        """,
        unsafe_allow_html=True,
    )