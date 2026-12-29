
import pandas as pd
import streamlit as st

from ui.cards import render_table_cards


from ui.mobile import inject_mobile_styles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_connection
from services.page_guard import require_page_context
from services.session_context import (
    require_business_membership,
    SessionContextError,
)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Inventory History | VYNTORA",
    page_icon="📜",
    layout="wide",
)

inject_mobile_styles()


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

membership = require_page_context()

user = membership.user
business = membership.business
role = membership.role

BUSINESS_ID = business.id


# ============================================================
# PAGE HEADER
# ============================================================

st.title("📜 Inventory Movement History")

st.caption(
    f"Business: {business.name} | "
    f"Account: {user.email} | "
    f"Role: {role.title()}"
)

st.write(
    "View previous stock adjustments, including quantities, "
    "reasons, and timestamps."
)

st.divider()


# ============================================================
# LOAD INVENTORY MOVEMENT HISTORY
# ============================================================

def load_movement_history(business_id):
    """
    Retrieve inventory movement records belonging
    exclusively to the authenticated business.

    Uses transaction-local tenant context and
    explicit business_id filtering.
    """

    try:
        membership = require_business_membership(business_id)
    except SessionContextError as exc:
        raise PermissionError(
            "You do not have access to this business."
        ) from exc

    if str(membership.business.id) != str(business_id):
        raise PermissionError("Business access validation failed.")

    query = text(
        """
        SELECT
            im.id AS "Movement ID",
            im.created_at AS "Date & Time",
            p.name AS "Product",
            p.category AS "Category",
            pv.sku AS "SKU",
            pv.size AS "Size",
            pv.color AS "Colour",
            pv.attributes AS "Other Attributes",
            pv.unit_of_measure AS "Unit",
            im.movement_type AS "Movement Type",
            im.previous_stock AS "Previous Stock",
            im.change_quantity AS "Change",
            im.new_stock AS "New Stock",
            im.reason AS "Reason"

        FROM public.inventory_movements im

        JOIN public.product_variants pv
            ON pv.id = im.variant_id
           AND pv.business_id = im.business_id

        JOIN public.products p
            ON p.id = pv.product_id
           AND p.business_id = pv.business_id

        WHERE im.business_id = :business_id
          AND pv.business_id = :business_id
          AND p.business_id = :business_id

        ORDER BY
            im.created_at DESC,
            im.id DESC
        """
    )

    with business_connection(business_id) as connection:

        result = connection.execute(
            query,
            {
                "business_id": str(business_id),
            },
        )

        # Materialize the complete result before
        # the database connection closes.
        history = pd.DataFrame(
            result.mappings().all()
        )

        return history


# ============================================================
# FETCH DATA
# ============================================================

try:

    history = load_movement_history(BUSINESS_ID)

except SQLAlchemyError:

    st.error(
        "Unable to load inventory history."
    )

    st.stop()


# ============================================================
# EMPTY STATE
# ============================================================

if history.empty:

    st.info(
        "No inventory movements have been recorded yet. "
        "Go to Inventory Management and make a stock adjustment "
        "to create your first history record."
    )

    st.stop()


# ============================================================
# SUMMARY METRICS
# ============================================================

total_movements = len(history)

total_added = int(
    history.loc[
        history["Change"] > 0,
        "Change",
    ].sum()
)

total_removed = abs(
    int(
        history.loc[
            history["Change"] < 0,
            "Change",
        ].sum()
    )
)


col1, col2, col3 = st.columns(3)

col1.metric(
    "Total Movements",
    f"{total_movements:,}",
)

col2.metric(
    "Units Added",
    f"{total_added:,}",
)

col3.metric(
    "Units Removed",
    f"{total_removed:,}",
)

st.divider()


# ============================================================
# SEARCH AND FILTER
# ============================================================

st.subheader("Search and Filter")

col1, col2 = st.columns(2)

with col1:

    search = st.text_input(
        "Search history",
        placeholder="Product name, SKU, or reason",
    )

with col2:

    movement_types = [
        "All"
    ] + sorted(
        history["Movement Type"]
        .dropna()
        .unique()
        .tolist()
    )

    selected_type = st.selectbox(
        "Movement Type",
        movement_types,
    )


# ============================================================
# APPLY FILTERS
# ============================================================

filtered = history.copy()


# ------------------------------------------------------------
# SEARCH
# ------------------------------------------------------------

if search.strip():

    term = search.strip().lower()

    search_columns = [
        "Product",
        "SKU",
        "Reason",
        "Category",
    ]

    mask = filtered[search_columns].apply(
        lambda column: column.astype(str)
        .str.lower()
        .str.contains(
            term,
            regex=False,
        )
    ).any(axis=1)

    filtered = filtered[mask]


# ------------------------------------------------------------
# MOVEMENT TYPE FILTER
# ------------------------------------------------------------

if selected_type != "All":

    filtered = filtered[
        filtered["Movement Type"] == selected_type
    ]


# ============================================================
# DISPLAY MOVEMENT RECORDS
# ============================================================

st.divider()

st.subheader("Movement Records")

display_history = filtered.copy()

if not display_history.empty:

    display_history["Date & Time"] = pd.to_datetime(
        display_history["Date & Time"],
        errors="coerce",
    ).dt.strftime(
        "%d %b %Y, %I:%M:%S %p"
    )

    display_history["Change"] = (
        display_history["Change"].apply(
            lambda value: (
                f"+{value}"
                if value > 0
                else str(value)
            )
        )
    )

    render_table_cards(
            display_history,
            key="3_Inventory_History_table_1",
        )

else:

    st.info(
        "No inventory movement records match your filters."
    )


st.caption(
    f"Showing {len(filtered):,} of "
    f"{total_movements:,} records."
)


# ============================================================
# CSV EXPORT
# ============================================================

if not filtered.empty:

    csv_data = filtered.to_csv(
        index=False,
    ).encode("utf-8-sig")

    st.download_button(
        label="Download History as CSV",
        data=csv_data,
        file_name="inventory_movement_history.csv",
        mime="text/csv",
    )
