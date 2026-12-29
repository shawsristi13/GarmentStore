import logging

import pandas as pd
import streamlit as st

from services.inventory import (
    get_inventory,
    get_inventory_movements,
    adjust_stock,
    InventoryError,
    InventoryAuthorizationError,
)

from services.page_guard import require_page_context
from services.catalog import format_variant_attributes


logger = logging.getLogger(__name__)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Inventory | VYNTORA",
    page_icon="📦",
    layout="wide",
)


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

membership = require_page_context()

user = membership.user
business = membership.business

business_id = business.id
role = membership.role

can_adjust_stock = role in {"owner", "manager"}


# ============================================================
# CURRENCY CONFIGURATION
# ============================================================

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
# PAGE HEADER
# ============================================================

st.title("📦 Inventory Management")

st.caption(
    f"Business: {business.name} | "
    f"Account: {user.email} | "
    f"Role: {role.title()}"
)

st.write(
    "Monitor stock levels, manage inventory adjustments "
    "and review stock movement history."
)

st.divider()


# ============================================================
# LOAD INVENTORY
# ============================================================

try:

    rows = get_inventory(business_id)

except InventoryAuthorizationError:

    st.error(
        "You do not have permission to access this inventory."
    )

    st.stop()

except InventoryError:

    logger.exception(
        "Unable to load business inventory."
    )

    st.error(
        "Unable to load inventory for this business."
    )

    st.stop()


# ============================================================
# INVENTORY OVERVIEW
# ============================================================

if not rows:

    st.info(
        "No active product variants found. "
        "Add products first."
    )

    st.stop()


dataframe = pd.DataFrame(rows)


total_variants = len(dataframe)

total_units = int(
    dataframe["stock_quantity"].sum()
)

low_stock = dataframe[
    (dataframe["stock_quantity"] > 0)
    &
    (
        dataframe["stock_quantity"]
        <= dataframe["low_stock_threshold"]
    )
]

out_of_stock = dataframe[
    dataframe["stock_quantity"] == 0
]


# ============================================================
# INVENTORY CONSISTENCY CHECK
# ============================================================

inconsistent_items = dataframe[
    dataframe["stock_consistent"] == False
]

if not inconsistent_items.empty:

    st.error(
        f"{len(inconsistent_items)} variant(s) have inconsistent "
        "stock values. Inventory adjustments will be blocked "
        "for those variants until reconciliation is completed."
    )


# ============================================================
# INVENTORY METRICS
# ============================================================

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "Product Variants",
    total_variants,
)

col2.metric(
    "Total Units",
    total_units,
)

col3.metric(
    "Low Stock Variants",
    len(low_stock),
)

col4.metric(
    "Out of Stock",
    len(out_of_stock),
)

st.divider()


# ============================================================
# SEARCH AND FILTERS
# ============================================================

st.subheader("Current Inventory")

col1, col2 = st.columns([2, 1])

with col1:

    search = st.text_input(
        "Search inventory",
        placeholder="Product name, SKU, size, or colour",
    )

with col2:

    filter_type = st.selectbox(
        "Filter inventory",
        [
            "All Items",
            "Low Stock",
            "Out of Stock",
            "In Stock",
        ],
    )


filtered = dataframe.copy()


# ------------------------------------------------------------
# SEARCH
# ------------------------------------------------------------

if search.strip():

    search_term = search.strip().lower()

    searchable_columns = [
        "product",
        "category",
        "sku",
        "size",
        "color",
        "attributes",
        "unit_of_measure",
    ]

    mask = filtered[searchable_columns].apply(
        lambda column: (
            column.astype(str)
            .str.lower()
            .str.contains(
                search_term,
                regex=False,
            )
        )
    ).any(axis=1)

    filtered = filtered[mask]


# ------------------------------------------------------------
# FILTER
# ------------------------------------------------------------

if filter_type == "Low Stock":

    filtered = filtered[
        (filtered["stock_quantity"] > 0)
        &
        (
            filtered["stock_quantity"]
            <= filtered["low_stock_threshold"]
        )
    ]

elif filter_type == "Out of Stock":

    filtered = filtered[
        filtered["stock_quantity"] == 0
    ]

elif filter_type == "In Stock":

    filtered = filtered[
        filtered["stock_quantity"] > 0
    ]


# ============================================================
# DISPLAY INVENTORY
# ============================================================

display_dataframe = filtered.copy()

# Build this as a list rather than DataFrame.apply(axis=1). When a search
# returns zero rows, pandas may return an empty DataFrame from apply, which
# cannot be assigned to a single column. A list handles empty and non-empty
# results consistently.
display_dataframe["attributes"] = [
    format_variant_attributes(
        row["attributes"], row["size"], row["color"]
    )
    for _, row in display_dataframe.iterrows()
]

display_dataframe = display_dataframe[
    [
        "product",
        "category",
        "sku",
        "size",
        "color",
        "attributes",
        "unit_of_measure",
        "stock_quantity",
        "low_stock_threshold",
        "purchase_price",
        "selling_price",
        "stock_consistent",
    ]
].copy()


display_dataframe = display_dataframe.rename(
    columns={
        "product": "Product",
        "category": "Category",
        "sku": "SKU",
        "size": "Size / Option",
        "color": "Colour / Model",
        "attributes": "Other Attributes",
        "unit_of_measure": "Unit",
        "stock_quantity": "Stock",
        "low_stock_threshold": "Low Stock Limit",
        "purchase_price": f"Purchase Price ({currency_symbol})",
        "selling_price": f"Selling Price ({currency_symbol})",
        "stock_consistent": "Stock Consistent",
    }
)


st.dataframe(
    display_dataframe,
    width="stretch",
    hide_index=True,
)

st.caption(
    f"Showing {len(filtered)} variant(s)."
)


# ============================================================
# INVENTORY ALERTS
# ============================================================

if not low_stock.empty:

    st.warning(
        f"{len(low_stock)} variant(s) have reached "
        "their low-stock threshold."
    )


if not out_of_stock.empty:

    st.error(
        f"{len(out_of_stock)} variant(s) are out of stock."
    )


st.divider()


# ============================================================
# STOCK ADJUSTMENT
# ============================================================

st.subheader("Adjust Stock")

if not can_adjust_stock:

    st.info(
        "You have read-only inventory access. "
        "Only owners and managers can adjust stock."
    )

else:

    st.write(
        "Use this form for physical stock corrections, "
        "damaged items, stock additions or other manual adjustments."
    )

    # Only show active, consistent variants in the form.
    # The service also independently checks these conditions.

    adjustable_items = filtered[
        filtered["stock_consistent"] == True
    ]

    # Use the full inventory rather than the filtered table
    # so a search does not unintentionally restrict choices.

    adjustable_items = dataframe[
        dataframe["stock_consistent"] == True
    ]

    if adjustable_items.empty:

        st.warning(
            "No inventory variants are currently available "
            "for adjustment."
        )

    else:

        variant_options = {
            (
                f"{row['product']} | "
                f"{row['sku']} | "
                f"{format_variant_attributes(row['attributes'], row['size'], row['color'], row['unit_of_measure'])} | "
                f"Stock: {row['stock_quantity']}"
            ): int(row["variant_id"])
            for _, row in adjustable_items.iterrows()
        }

        with st.form("inventory_adjustment_form"):

            selected_label = st.selectbox(
                "Select Product Variant",
                options=list(variant_options.keys()),
            )

            adjustment_type = st.selectbox(
                "Adjustment Type",
                [
                    "Add Stock",
                    "Remove Stock",
                    "Set Exact Stock",
                ],
            )

            amount = st.number_input(
                "Quantity",
                min_value=0,
                value=1,
                step=1,
            )

            reason = st.text_input(
                "Reason *",
                placeholder=(
                    "Physical stock count, damaged garment, "
                    "opening correction, etc."
                ),
            )

            submitted = st.form_submit_button(
                "Update Inventory",
                type="primary",
                use_container_width=True,
            )

        if submitted:

            operation_map = {
                "Add Stock": "ADD",
                "Remove Stock": "REMOVE",
                "Set Exact Stock": "SET",
            }

            try:

                result = adjust_stock(
                    business_id=business_id,
                    variant_id=variant_options[selected_label],
                    adjustment_type=operation_map[adjustment_type],
                    amount=int(amount),
                    reason=reason,
                )

                st.success(
                    f"Stock updated for SKU {result['sku']}: "
                    f"{result['previous_stock']} → "
                    f"{result['new_stock']} units."
                )

                if result["movement_recorded"]:

                    st.caption(
                        f"Inventory movement ID: "
                        f"{result['movement_id']}"
                    )

                else:

                    st.info(
                        "The requested stock level was already current. "
                        "No new inventory movement was necessary."
                    )

                st.rerun()

            except InventoryAuthorizationError:

                st.error(
                    "You are not authorized to adjust inventory."
                )

            except InventoryError as error:

                st.error(str(error))

            except Exception:

                logger.exception(
                    "Unexpected inventory adjustment error."
                )

                st.error(
                    "An unexpected error occurred while updating stock."
                )


st.divider()


# ============================================================
# INVENTORY MOVEMENT HISTORY
# ============================================================

st.subheader("📋 Inventory Movement History")

st.caption(
    "Review stock additions, removals, corrections, "
    "sales, returns, exchanges and opening stock movements."
)

try:

    movement_rows = get_inventory_movements(
        business_id,
        limit=100,
    )

    if movement_rows:

        movement_dataframe = pd.DataFrame(movement_rows)

        movement_dataframe = movement_dataframe.rename(
            columns={
                "movement_id": "Movement ID",
                "created_at": "Date",
                "product": "Product",
                "sku": "SKU",
                "movement_type": "Movement Type",
                "previous_stock": "Previous Stock",
                "change_quantity": "Change",
                "new_stock": "New Stock",
                "reason": "Reason",
                "variant_id": "Variant ID",
            }
        )

        movement_dataframe["Date"] = pd.to_datetime(
            movement_dataframe["Date"],
            errors="coerce",
        ).dt.strftime("%d-%m-%Y %H:%M")

        movement_search = st.text_input(
            "Search movement history",
            placeholder="Product, SKU, movement type or reason",
        )

        if movement_search.strip():

            movement_term = movement_search.strip().lower()

            search_columns = [
                "Product",
                "SKU",
                "Movement Type",
                "Reason",
            ]

            mask = movement_dataframe[search_columns].apply(
                lambda column: (
                    column.astype(str)
                    .str.lower()
                    .str.contains(
                        movement_term,
                        regex=False,
                    )
                )
            ).any(axis=1)

            movement_dataframe = movement_dataframe[mask]

        st.dataframe(
            movement_dataframe.drop(columns=["Variant ID"]),
            width="stretch",
            hide_index=True,
        )

        st.caption(
            "Showing up to the latest 100 inventory movements."
        )

    else:

        st.info(
            "No inventory movements have been recorded yet."
        )

except InventoryError:

    logger.exception(
        "Unable to load inventory movement history."
    )

    st.error(
        "Could not load inventory movement history."
    )