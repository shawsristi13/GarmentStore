
import pandas as pd
import streamlit as st

from ui.cards import render_table_cards


from ui.mobile import inject_mobile_styles
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session

from database.models import (
    Product,
    ProductVariant,
    Purchase,
    PurchaseItem,
    Supplier,
)

from services.purchases import create_purchase
from services.page_guard import require_page_context
from services.catalog import format_variant_attributes


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Purchases | VYNTORA",
    page_icon="🛍️",
    layout="wide",
)

inject_mobile_styles()


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

context = require_page_context()

user = context.user
business = context.business
role = context.role

BUSINESS_ID = business.id

CAN_MANAGE_PURCHASES = role in ("owner", "manager")


# ============================================================
# PAGE HEADER
# ============================================================

st.title("🛍️ Purchase Management")

st.caption(
    f"Business: {business.name} | "
    f"Account: {user.email} | "
    f"Role: {role.title()}"
)

st.write(
    "Record supplier purchases and automatically update inventory."
)

if not CAN_MANAGE_PURCHASES:

    st.info(
        "You have read-only access to purchase records. "
        "Contact your business owner or manager to record purchases."
    )

st.divider()


# ============================================================
# LOAD SUPPLIERS
# ============================================================

def load_suppliers(business_id):
    """
    Retrieve active suppliers belonging to the current business.

    Returns dictionaries instead of detached ORM objects.
    """

    with business_session(business_id) as session:

        suppliers = session.execute(
            select(Supplier)
            .where(
                Supplier.business_id == business_id,
                Supplier.is_active.is_(True),
            )
            .order_by(Supplier.name)
        ).scalars().all()

        return [
            {
                "id": supplier.id,
                "name": supplier.name,
                "phone": supplier.phone,
            }
            for supplier in suppliers
        ]


# ============================================================
# LOAD PRODUCT VARIANTS
# ============================================================

def load_variants(business_id):
    """
    Retrieve active product variants belonging
    to the current business.
    """

    with business_session(business_id) as session:

        rows = session.execute(
            select(ProductVariant, Product)
            .join(
                Product,
                (Product.id == ProductVariant.product_id)
                & (Product.business_id == ProductVariant.business_id),
            )
            .where(
                ProductVariant.business_id == business_id,
                Product.business_id == business_id,
                ProductVariant.is_active.is_(True),
                Product.is_active.is_(True),
            )
            .order_by(
                Product.name,
                ProductVariant.size,
                ProductVariant.color,
            )
        ).all()

        return [
            {
                "id": variant.id,
                "label": (
                    f"{product.name} | "
                    f"{format_variant_attributes(variant.attributes, variant.size, variant.color, variant.unit_of_measure)} | "
                    f"SKU: {variant.sku}"
                ),
                "stock": int(variant.stock_quantity or 0),
                "purchase_price": float(
                    variant.purchase_price or 0
                ),
            }
            for variant, product in rows
        ]


# ============================================================
# LOAD PURCHASE HISTORY
# ============================================================

def load_purchase_history(business_id):
    """
    Retrieve purchase history with supplier information.

    Extract all required values while the session is active.
    """

    with business_session(business_id) as session:

        rows = session.execute(
            select(Purchase, Supplier)
            .join(
                Supplier,
                (Supplier.id == Purchase.supplier_id)
                & (Supplier.business_id == Purchase.business_id),
            )
            .where(
                Purchase.business_id == business_id,
                Supplier.business_id == business_id,
            )
            .order_by(
                Purchase.purchase_date.desc(),
                Purchase.id.desc(),
            )
        ).all()

        return [
            {
                "Purchase ID": purchase.id,
                "Date": (
                    purchase.purchase_date.strftime("%d-%m-%Y %H:%M")
                    if purchase.purchase_date
                    else ""
                ),
                "Supplier": supplier.name,
                "Invoice Number": purchase.invoice_number or "-",
                "Total Amount (₹)": float(
                    purchase.total_amount or 0
                ),
                "Notes": purchase.notes or "",
            }
            for purchase, supplier in rows
        ]


# ============================================================
# LOAD PURCHASE DETAILS
# ============================================================

def load_purchase_details(business_id, purchase_id):
    """
    Retrieve line items for a specific purchase.

    Returns dictionaries to avoid detached ORM instances.
    """

    with business_session(business_id) as session:

        rows = session.execute(
            select(
                PurchaseItem,
                ProductVariant,
                Product,
            )
            .join(
                ProductVariant,
                (ProductVariant.id == PurchaseItem.variant_id)
                & (
                    ProductVariant.business_id
                    == PurchaseItem.business_id
                ),
            )
            .join(
                Product,
                (Product.id == ProductVariant.product_id)
                & (
                    Product.business_id
                    == ProductVariant.business_id
                ),
            )
            .where(
                PurchaseItem.business_id == business_id,
                PurchaseItem.purchase_id == purchase_id,
                ProductVariant.business_id == business_id,
                Product.business_id == business_id,
            )
            .order_by(PurchaseItem.id)
        ).all()

        return [
            {
                "Product": product.name,
                "SKU": variant.sku,
                "Variant Details": format_variant_attributes(
                    variant.attributes, variant.size, variant.color, variant.unit_of_measure
                ),
                "Quantity": item.quantity,
                "Purchase Price (₹)": float(
                    item.purchase_price
                ),
                "Subtotal (₹)": float(item.subtotal),
            }
            for item, variant, product in rows
        ]


# ============================================================
# LOAD PAGE DATA
# ============================================================

try:

    suppliers = load_suppliers(BUSINESS_ID)

    variants = load_variants(BUSINESS_ID)

    history = load_purchase_history(BUSINESS_ID)

except SQLAlchemyError:

    st.error(
        "Unable to load purchase information from the database."
    )

    st.stop()


# ============================================================
# TABS
# ============================================================

if CAN_MANAGE_PURCHASES:

    tab_new, tab_history = st.tabs(
        [
            "➕ New Purchase",
            "📋 Purchase History",
        ]
    )

else:

    tab_history = st.container()


# ============================================================
# NEW PURCHASE
# ============================================================

if CAN_MANAGE_PURCHASES:

    with tab_new:

        st.subheader("Record a New Purchase")

        if not suppliers:

            st.warning(
                "No active suppliers found. "
                "Add a supplier on the Suppliers page first."
            )

        elif not variants:

            st.warning(
                "No active product variants found. "
                "Add products on the Products page first."
            )

        else:

            supplier_options = {
                (
                    f"{supplier['name']} — {supplier['phone']}"
                    f" | ID {supplier['id']}"
                ): supplier["id"]

                for supplier in suppliers
            }

            variant_by_id = {
                variant["id"]: variant
                for variant in variants
            }

            variant_ids = list(variant_by_id.keys())

            # ------------------------------------------------
            # INITIALIZE CART
            # ------------------------------------------------

            if "purchase_cart" not in st.session_state:

                st.session_state["purchase_cart"] = [
                    {
                        "variant_id": variants[0]["id"],
                        "quantity": 1,
                        "purchase_price": variants[0]["purchase_price"],
                    }
                ]

            cart = st.session_state["purchase_cart"]

            # Remove invalid variants from stale session data.

            for item in cart:

                if item["variant_id"] not in variant_by_id:

                    item["variant_id"] = variants[0]["id"]

                    item["purchase_price"] = (
                        variants[0]["purchase_price"]
                    )

            # ------------------------------------------------
            # PURCHASE FORM
            # ------------------------------------------------

            with st.form(
                "purchase_form",
                clear_on_submit=False,
            ):

                selected_supplier_label = st.selectbox(
                    "Supplier",
                    options=list(supplier_options.keys()),
                )

                invoice_number = st.text_input(
                    "Supplier Invoice Number (optional)",
                    max_chars=100,
                )

                notes = st.text_area(
                    "Notes (optional)"
                )

                st.markdown("### Products")

                number_of_items = st.number_input(
                    "Number of product lines",
                    min_value=1,
                    max_value=30,
                    value=max(1, min(len(cart), 30)),
                    step=1,
                )

                while len(cart) < number_of_items:

                    cart.append(
                        {
                            "variant_id": variants[0]["id"],
                            "quantity": 1,
                            "purchase_price": variants[0]["purchase_price"],
                        }
                    )

                while len(cart) > number_of_items:

                    cart.pop()

                total_amount = 0.0

                # --------------------------------------------
                # PURCHASE LINE ITEMS
                # --------------------------------------------

                for index in range(int(number_of_items)):

                    item = cart[index]

                    selected_variant_id = item["variant_id"]

                    st.markdown(
                        f"**Product line {index + 1}**"
                    )

                    col1, col2, col3 = st.columns(
                        [3, 1, 2]
                    )

                    with col1:

                        chosen_variant_id = st.selectbox(
                            "Product variant",
                            options=variant_ids,
                            index=variant_ids.index(
                                selected_variant_id
                            ),
                            format_func=lambda variant_id: (
                                variant_by_id[variant_id]["label"]
                            ),
                            key=f"purchase_variant_{index}",
                        )

                    with col2:

                        quantity = st.number_input(
                            "Quantity",
                            min_value=1,
                            max_value=100000,
                            value=max(
                                1,
                                int(item["quantity"]),
                            ),
                            step=1,
                            key=f"purchase_quantity_{index}",
                        )

                    with col3:

                        default_price = (
                            item["purchase_price"]
                            if item["variant_id"] == chosen_variant_id
                            else variant_by_id[
                                chosen_variant_id
                            ]["purchase_price"]
                        )

                        purchase_price = st.number_input(
                            "Purchase price per item (₹)",
                            min_value=0.0,
                            max_value=10000000.0,
                            value=max(
                                0.0,
                                float(default_price),
                            ),
                            step=1.0,
                            format="%.2f",
                            key=f"purchase_price_{index}",
                        )

                    subtotal = (
                        float(quantity)
                        * float(purchase_price)
                    )

                    total_amount += subtotal

                    st.caption(
                        f"Current stock: "
                        f"{variant_by_id[chosen_variant_id]['stock']} "
                        f"units · Line subtotal: ₹{subtotal:,.2f}"
                    )

                    cart[index] = {
                        "variant_id": chosen_variant_id,
                        "quantity": int(quantity),
                        "purchase_price": float(purchase_price),
                    }

                st.divider()

                st.subheader(
                    f"Total Purchase Amount: ₹{total_amount:,.2f}"
                )

                submitted = st.form_submit_button(
                    "Save Purchase and Update Inventory",
                    type="primary",
                    width="stretch",
                )

                # --------------------------------------------
                # SUBMIT PURCHASE
                # --------------------------------------------

                if submitted:

                    duplicate_ids = [
                        item["variant_id"]
                        for item in cart
                        if sum(
                            1
                            for other in cart
                            if other["variant_id"]
                            == item["variant_id"]
                        ) > 1
                    ]

                    if duplicate_ids:

                        st.error(
                            "The same product variant is selected "
                            "more than once. Combine its quantity "
                            "into a single product line."
                        )

                    else:

                        try:

                            result = create_purchase(
                                business_id=BUSINESS_ID,
                                supplier_id=supplier_options[
                                    selected_supplier_label
                                ],
                                items=cart,
                                invoice_number=invoice_number,
                                notes=notes,
                            )

                            if result["success"]:

                                st.session_state["purchase_cart"] = [
                                    {
                                        "variant_id": variants[0]["id"],
                                        "quantity": 1,
                                        "purchase_price": (
                                            variants[0]["purchase_price"]
                                        ),
                                    }
                                ]

                                st.success(
                                    f"{result['message']} "
                                    f"Purchase ID: {result['purchase_id']} "
                                    f"| Total: ₹"
                                    f"{float(result['total_amount']):,.2f}"
                                )

                                st.rerun()

                            else:

                                st.error(result["message"])

                        except SQLAlchemyError:

                            st.error(
                                "A database error occurred while recording "
                                "the purchase."
                            )

                        except Exception:

                            st.error(
                                "An unexpected error occurred while "
                                "recording the purchase."
                            )


# ============================================================
# PURCHASE HISTORY
# ============================================================

with tab_history:

    st.subheader("Previous Purchases")

    if history:

        history_df = pd.DataFrame(history)

        render_table_cards(
            history_df,
            key="5_Purchases_table_1",
        )

        csv_data = history_df.to_csv(
            index=False
        ).encode("utf-8-sig")

        st.download_button(
            "Download Purchase History (CSV)",
            data=csv_data,
            file_name="purchase_history.csv",
            mime="text/csv",
        )

        purchase_ids = [
            row["Purchase ID"]
            for row in history
        ]

        selected_purchase_id = st.selectbox(
            "View purchase details",
            options=purchase_ids,
            format_func=lambda purchase_id: (
                f"Purchase #{purchase_id}"
            ),
        )

        try:

            details = load_purchase_details(
                BUSINESS_ID,
                selected_purchase_id,
            )

            if details:

                detail_df = pd.DataFrame(details)

                render_table_cards(
            detail_df,
            key="5_Purchases_table_2",
        )

            else:

                st.info(
                    "No line items found for this purchase."
                )

        except SQLAlchemyError:

            st.error(
                "Unable to load purchase details."
            )

    else:

        st.info(
            "No purchases recorded yet."
        )
