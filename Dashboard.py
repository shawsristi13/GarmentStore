
import pandas as pd
import streamlit as st

from ui.mobile import inject_mobile_styles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_connection

from ui.authentication import (
    render_authentication,
    render_workspace_switcher,
)

from services.session_context import logout


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="VYNTORA",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="auto",
)

inject_mobile_styles()


# ============================================================
# AUTHENTICATION
# ============================================================

membership = render_authentication()

if membership is None:

    st.markdown(
        """
        <style>
            [data-testid="stSidebar"] {
                display: none !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.stop()


# ============================================================
# BUSINESS CONTEXT
# ============================================================

user = membership.user
business = membership.business
role = membership.role

BUSINESS_ID = business.id

CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

currency_symbol = CURRENCY_SYMBOLS.get(
    business.currency,
    business.currency + " ",
)


# ============================================================
# DATABASE HELPERS
# ============================================================

def fetch_data(query, params=None):

    parameters = {
        "business_id": BUSINESS_ID,
    }

    if params:
        parameters.update(params)

    with business_connection(BUSINESS_ID) as connection:

        result = connection.execute(
            text(query),
            parameters,
        )

        return pd.DataFrame(
            result.mappings().all()
        )


def format_currency(value):

    return f"{currency_symbol}{float(value or 0):,.2f}"


def format_integer(value):

    return f"{int(value or 0):,}"


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    st.markdown("# ◆ VYNTORA")

    st.caption("Business Management Platform")

    st.divider()

    st.markdown(f"**Business:** {business.name}")

    st.caption(f"Account: {user.email}")

    st.caption(f"Role: {role.title()}")

    render_workspace_switcher(membership)

    st.divider()

    if st.button(
        "Logout",
        use_container_width=True,
    ):

        logout()


# ============================================================
# MAIN DASHBOARD
# ============================================================

st.title(f"Welcome to {business.name}")

st.caption(
    "Manage your business operations from one place."
)

if st.button("Refresh Dashboard"):
    st.rerun()

st.divider()


# ============================================================
# MOBILE-FRIENDLY PAGE NAVIGATION
# ============================================================

st.header("Business Overview")

st.subheader("Quick Navigation")

with st.container(key="mobile_navigation"):

    st.page_link("pages/1_Products.py", label="Products", icon="📦")
    st.page_link("pages/2_Inventory.py", label="Inventory", icon="📊")
    st.page_link("pages/3_Inventory_History.py", label="History", icon="📋")
    st.page_link("pages/4_Suppliers.py", label="Suppliers", icon="🏭")
    st.page_link("pages/5_Purchases.py", label="Purchases", icon="🛒")
    st.page_link("pages/6_Sales.py", label="Sales", icon="💳")
    st.page_link("pages/7_Returns.py", label="Returns", icon="↩️")
    st.page_link("pages/8_Exchanges.py", label="Exchanges", icon="🔄")
    st.page_link("pages/9_Expenses.py", label="Expenses", icon="💰")
    st.page_link("pages/10_Reports.py", label="Reports", icon="📈")

st.divider()


# ============================================================
# DASHBOARD DATA
# ============================================================

try:

    # ========================================================
    # DATABASE DIAGNOSTICS
    # ========================================================

    with st.expander("Database Diagnostics"):

        diagnostics = fetch_data("""
            SELECT
                current_database() AS database_name,
                current_schema() AS schema_name
        """)

        inventory_check = fetch_data("""
            SELECT
                (
                    SELECT COUNT(*)
                    FROM products
                    WHERE business_id = :business_id
                      AND is_active = TRUE
                ) AS total_products,

                (
                    SELECT COUNT(*)
                    FROM product_variants
                    WHERE business_id = :business_id
                      AND is_active = TRUE
                ) AS total_variants,

                (
                    SELECT COALESCE(SUM(stock_quantity), 0)
                    FROM product_variants
                    WHERE business_id = :business_id
                      AND is_active = TRUE
                ) AS total_stock,

                (
                    SELECT COUNT(*)
                    FROM product_variants
                    WHERE business_id = :business_id
                      AND is_active = TRUE
                      AND stock_quantity > 0
                ) AS variants_with_stock
        """)

        st.write("Database connection:")

        st.dataframe(
            diagnostics,
            hide_index=True,
        )

        st.write("Business inventory:")

        st.dataframe(
            inventory_check,
            hide_index=True,
        )


    # ========================================================
    # DASHBOARD SUMMARY
    # ========================================================

    summary = fetch_data("""
        SELECT
            (
                SELECT COUNT(*)
                FROM products
                WHERE business_id = :business_id
                  AND is_active = TRUE
            ) AS total_products,

            (
                SELECT COALESCE(SUM(stock_quantity), 0)
                FROM product_variants
                WHERE business_id = :business_id
                  AND is_active = TRUE
            ) AS total_stock_units,

            (
                SELECT COALESCE(SUM(total_amount), 0)
                FROM sales
                WHERE business_id = :business_id
                  AND sale_date >= CURRENT_DATE
                  AND sale_date < CURRENT_DATE + INTERVAL '1 day'
            ) AS today_sales,

            (
                SELECT COUNT(*)
                FROM product_variants
                WHERE business_id = :business_id
                  AND is_active = TRUE
                  AND stock_quantity <= low_stock_threshold
            ) AS low_stock_items,

            (
                SELECT COUNT(*)
                FROM sales
                WHERE business_id = :business_id
                  AND sale_date >= CURRENT_DATE
                  AND sale_date < CURRENT_DATE + INTERVAL '1 day'
            ) AS today_transactions
    """)

    metrics = summary.iloc[0]


    # ========================================================
    # DASHBOARD METRICS
    # ========================================================

    col1, col2, col3, col4 = st.columns(4)

    with col1:

        st.metric(
            "Active Products",
            format_integer(metrics["total_products"]),
        )

    with col2:

        st.metric(
            "Total Stock Units",
            format_integer(metrics["total_stock_units"]),
        )

    with col3:

        st.metric(
            "Today's Sales",
            format_currency(metrics["today_sales"]),
        )

    with col4:

        st.metric(
            "Low-Stock Variants",
            format_integer(metrics["low_stock_items"]),
        )

    st.metric(
        "Today's Sales Transactions",
        format_integer(metrics["today_transactions"]),
    )

    st.caption(
        "Low-stock variants include items whose stock "
        "is equal to or below their configured threshold."
    )

    st.divider()


    # ========================================================
    # LOW-STOCK ALERTS
    # ========================================================

    st.subheader("Low-Stock Alerts")

    low_stock = fetch_data("""
        SELECT
            p.name AS product,
            p.category,
            pv.sku,
            pv.size,
            pv.color,
            pv.stock_quantity AS stock,
            pv.low_stock_threshold AS threshold

        FROM product_variants pv

        JOIN products p
            ON p.id = pv.product_id
           AND p.business_id = pv.business_id

        WHERE p.business_id = :business_id
          AND pv.business_id = :business_id
          AND p.is_active = TRUE
          AND pv.is_active = TRUE
          AND pv.stock_quantity <= pv.low_stock_threshold

        ORDER BY pv.stock_quantity ASC, p.name ASC

        LIMIT 20
    """)

    if low_stock.empty:

        st.success("No low-stock items.")

    else:

        for index, item in low_stock.iterrows():

            item_key = str(index)

            with st.container(border=True):

                st.markdown(
                    f"**{item['product']}**"
                )

                st.caption(
                    f"SKU: {item['sku']}"
                )

                st.markdown(
                    f"🔴 **Current Stock:** {item['stock']}"
                )

                if st.button(
                    "View Details",
                    key=f"dashboard_low_stock_{item_key}",
                    use_container_width=True,
                ):

                    st.session_state[
                        "dashboard_selected_low_stock"
                    ] = item_key

                if st.session_state.get(
                    "dashboard_selected_low_stock"
                ) == item_key:

                    st.divider()

                    st.markdown("#### Low-Stock Details")

                    st.write(
                        f"**Product:** {item['product']}"
                    )

                    st.write(
                        f"**Category:** {item['category']}"
                    )

                    st.write(
                        f"**SKU:** {item['sku']}"
                    )

                    st.write(
                        f"**Size / Option:** {item['size']}"
                    )

                    st.write(
                        f"**Colour / Model:** {item['color']}"
                    )

                    st.write(
                        f"**Current Stock:** {item['stock']}"
                    )

                    st.write(
                        f"**Low Stock Threshold:** {item['threshold']}"
                    )

                    if st.button(
                        "Hide Details",
                        key=f"dashboard_hide_low_stock_{item_key}",
                        use_container_width=True,
                    ):

                        st.session_state[
                            "dashboard_selected_low_stock"
                        ] = None

                        st.rerun()

        st.caption(
            "Showing up to 20 low-stock variants."
        )

    st.divider()


    # ========================================================
    # RECENT SALES
    # ========================================================

    st.subheader("Recent Sales")

    recent_sales = fetch_data("""
        SELECT
            invoice_number AS invoice,
            sale_date AS date,
            COALESCE(
                customer_name,
                'Walk-in Customer'
            ) AS customer,
            total_amount AS total,
            payment_method AS payment

        FROM sales

        WHERE business_id = :business_id

        ORDER BY sale_date DESC, id DESC

        LIMIT 10
    """)

    if recent_sales.empty:

        st.info("No sales have been recorded yet.")

    else:

        for _, sale in recent_sales.iterrows():

            invoice = str(sale["invoice"])

            with st.container(border=True):

                st.markdown(
                    f"**Invoice: {invoice}**"
                )

                st.caption(
                    f"Customer: {sale['customer']}"
                )

                st.markdown(
                    f"**Total: {format_currency(sale['total'])}**"
                )

                if st.button(
                    "View Details",
                    key=f"dashboard_sale_{invoice}",
                    use_container_width=True,
                ):

                    st.session_state[
                        "dashboard_selected_sale"
                    ] = invoice

                if st.session_state.get(
                    "dashboard_selected_sale"
                ) == invoice:

                    st.divider()

                    st.markdown("#### Sales Details")

                    st.write(
                        f"**Invoice:** {invoice}"
                    )

                    st.write(
                        f"**Customer:** {sale['customer']}"
                    )

                    st.write(
                        f"**Date:** {sale['date']}"
                    )

                    st.write(
                        f"**Total Amount:** "
                        f"{format_currency(sale['total'])}"
                    )

                    st.write(
                        f"**Payment Method:** {sale['payment']}"
                    )

                    if st.button(
                        "Hide Details",
                        key=f"dashboard_hide_sale_{invoice}",
                        use_container_width=True,
                    ):

                        st.session_state[
                            "dashboard_selected_sale"
                        ] = None

                        st.rerun()

    st.divider()


    # ========================================================
    # RECENT INVENTORY ACTIVITY
    # ========================================================

    st.subheader("Recent Inventory Activity")

    inventory_activity = fetch_data("""
        SELECT
            p.name AS product,
            pv.sku,
            pv.size,
            pv.color,
            im.movement_type AS activity,
            im.previous_stock AS previous_stock,
            im.change_quantity AS stock_change,
            im.new_stock AS current_stock,
            im.reason,
            im.created_at AS date

        FROM inventory_movements im

        JOIN product_variants pv
            ON pv.id = im.variant_id
           AND pv.business_id = im.business_id

        JOIN products p
            ON p.id = pv.product_id
           AND p.business_id = im.business_id

        WHERE im.business_id = :business_id
          AND pv.business_id = :business_id
          AND p.business_id = :business_id

        ORDER BY im.created_at DESC, im.id DESC

        LIMIT 10
    """)

    if inventory_activity.empty:

        st.info(
            "No inventory movements have been recorded."
        )

    else:

        for index, movement in inventory_activity.iterrows():

            movement_key = str(index)

            with st.container(border=True):

                st.markdown(
                    f"**{movement['product']}**"
                )

                st.caption(
                    f"SKU: {movement['sku']}"
                )

                st.write(
                    f"**Activity:** {movement['activity']}"
                )

                st.write(
                    f"**Current Stock:** {movement['current_stock']}"
                )

                if st.button(
                    "View Details",
                    key=f"dashboard_inventory_{movement_key}",
                    use_container_width=True,
                ):

                    st.session_state[
                        "dashboard_selected_movement"
                    ] = movement_key

                if st.session_state.get(
                    "dashboard_selected_movement"
                ) == movement_key:

                    st.divider()

                    st.markdown(
                        "#### Inventory Movement Details"
                    )

                    st.write(
                        f"**Product:** {movement['product']}"
                    )

                    st.write(
                        f"**SKU:** {movement['sku']}"
                    )

                    st.write(
                        f"**Size / Option:** {movement['size']}"
                    )

                    st.write(
                        f"**Colour / Model:** {movement['color']}"
                    )

                    st.write(
                        f"**Movement Type:** {movement['activity']}"
                    )

                    st.write(
                        f"**Previous Stock:** "
                        f"{movement['previous_stock']}"
                    )

                    st.write(
                        f"**Stock Change:** "
                        f"{movement['stock_change']}"
                    )

                    st.write(
                        f"**Current Stock:** "
                        f"{movement['current_stock']}"
                    )

                    st.write(
                        f"**Reason:** {movement['reason']}"
                    )

                    st.write(
                        f"**Date:** {movement['date']}"
                    )

                    if st.button(
                        "Hide Details",
                        key=f"dashboard_hide_inventory_{movement_key}",
                        use_container_width=True,
                    ):

                        st.session_state[
                            "dashboard_selected_movement"
                        ] = None

                        st.rerun()

    st.divider()


    # ========================================================
    # QUICK START
    # ========================================================

    st.subheader("Quick Start")

    st.write(
        "Use the navigation menu to manage your business."
    )

    col1, col2, col3 = st.columns(3)

    with col1:

        st.markdown("""
        **Products & Inventory**

        - Add products and variants
        - Check stock availability
        - Review inventory history
        """)

    with col2:

        st.markdown("""
        **Purchases & Sales**

        - Record supplier purchases
        - Create sales transactions
        - Manage returns and exchanges
        """)

    with col3:

        st.markdown("""
        **Business Management**

        - Maintain supplier records
        - Track operating expenses
        - Review reports and analytics
        """)


# ============================================================
# ERROR HANDLING
# ============================================================

except SQLAlchemyError as error:

    st.error(
        "The dashboard could not load business data."
    )

    with st.expander("Technical error details"):

        st.code(str(error))


except Exception as error:

    st.error(
        "An unexpected error occurred while loading the dashboard."
    )

    with st.expander("Technical error details"):

        st.code(str(error))
