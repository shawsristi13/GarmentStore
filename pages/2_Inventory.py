
import pandas as pd
import streamlit as st

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session
from database.models import Product, ProductVariant

from services.inventory import adjust_stock, InventoryError
from services.page_guard import require_page_context


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Inventory | VYNTORA",
    page_icon="📦",
    layout="wide",
)


# ============================================================
# AUTHORIZATION AND BUSINESS CONTEXT
# ============================================================

membership = require_page_context()

business = membership.business
business_id = business.id

can_adjust_stock = membership.role in {"owner", "manager"}


# ============================================================
# PAGE HEADER
# ============================================================

st.title("📦 Inventory Management")

st.caption(
    f"Business: {business.name} | "
    "Manage stock levels and inventory adjustments."
)

st.divider()


# ============================================================
# LOAD INVENTORY
# ============================================================

try:

    with business_session(business_id) as session:

        statement = (
            select(Product, ProductVariant)
            .join(
                ProductVariant,
                (Product.id == ProductVariant.product_id)
                & (Product.business_id == ProductVariant.business_id),
            )
            .where(
                Product.business_id == business_id,
                ProductVariant.business_id == business_id,
                Product.is_active.is_(True),
                ProductVariant.is_active.is_(True),
            )
            .order_by(
                Product.name.asc(),
                ProductVariant.size.asc(),
            )
        )

        results = session.execute(statement).all()

        # Extract all required values while the session is active.
        rows = []

        for product, variant in results:

            rows.append({
                "Variant ID": variant.id,
                "Product": product.name,
                "Category": product.category,
                "SKU": variant.sku,
                "Size": variant.size,
                "Colour": variant.color,
                "Stock": variant.stock_quantity,
                "Low Stock Limit": variant.low_stock_threshold,
                "Purchase Price": float(variant.purchase_price),
                "Selling Price": float(variant.selling_price),
            })


except SQLAlchemyError:

    st.error("Unable to load inventory for this business.")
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
total_units = int(dataframe["Stock"].sum())

low_stock = dataframe[
    (dataframe["Stock"] > 0)
    & (dataframe["Stock"] <= dataframe["Low Stock Limit"])
]

out_of_stock = dataframe[
    dataframe["Stock"] == 0
]


# ============================================================
# INVENTORY METRICS
# ============================================================

col1, col2, col3, col4 = st.columns(4)

col1.metric("Product Variants", total_variants)
col2.metric("Total Units", total_units)
col3.metric("Low Stock Variants", len(low_stock))
col4.metric("Out of Stock", len(out_of_stock))

st.divider()


# ============================================================
# SEARCH AND FILTERS
# ============================================================

st.subheader("Current Inventory")

search = st.text_input(
    "Search inventory",
    placeholder="Product name, SKU, size, or colour",
)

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
        "Product",
        "Category",
        "SKU",
        "Size",
        "Colour",
    ]

    mask = filtered[searchable_columns].apply(
        lambda column: column.astype(str)
        .str.lower()
        .str.contains(search_term, regex=False)
    ).any(axis=1)

    filtered = filtered[mask]


# ------------------------------------------------------------
# FILTER
# ------------------------------------------------------------

if filter_type == "Low Stock":

    filtered = filtered[
        (filtered["Stock"] > 0)
        & (filtered["Stock"] <= filtered["Low Stock Limit"])
    ]

elif filter_type == "Out of Stock":

    filtered = filtered[
        filtered["Stock"] == 0
    ]

elif filter_type == "In Stock":

    filtered = filtered[
        filtered["Stock"] > 0
    ]


# ============================================================
# DISPLAY INVENTORY
# ============================================================

st.dataframe(
    filtered.drop(columns=["Variant ID"]),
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


# ============================================================
# STOCK ADJUSTMENT
# ============================================================

st.divider()

st.subheader("Adjust Stock")


if not can_adjust_stock:

    st.info(
        "You have read-only inventory access. "
        "Only owners and managers can adjust stock."
    )

else:

    st.write(
        "Use this form for physical stock corrections, "
        "damaged items, or other manual adjustments."
    )

    # --------------------------------------------------------
    # PRODUCT VARIANT OPTIONS
    # --------------------------------------------------------

    variant_options = {
        (
            f"{row['Product']} | "
            f"{row['SKU']} | "
            f"{row['Size']} | "
            f"{row['Colour']} | "
            f"Stock: {row['Stock']}"
        ): row["Variant ID"]
        for _, row in dataframe.iterrows()
    }

    with st.form("inventory_adjustment_form"):

        selected_label = st.selectbox(
            "Select Product Variant",
            list(variant_options.keys()),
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
            placeholder="Physical stock count or damaged garment",
        )

        submitted = st.form_submit_button(
            "Update Inventory",
            type="primary",
            use_container_width=True,
        )

        if submitted:

            # ------------------------------------------------
            # VALIDATION
            # ------------------------------------------------

            if not reason.strip():

                st.error("Please provide a reason.")

            else:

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
                        reason=reason.strip(),
                    )

                    st.success(
                        f"Stock updated for SKU {result['sku']}: "
                        f"{result['previous_stock']} → "
                        f"{result['new_stock']} units."
                    )

                    st.rerun()

                except InventoryError as error:

                    st.error(str(error))

                except SQLAlchemyError:

                    st.error(
                        "A database error occurred while updating stock."
                    )

                except Exception:

                    st.error(
                        "An unexpected error occurred while updating stock."
                    )
