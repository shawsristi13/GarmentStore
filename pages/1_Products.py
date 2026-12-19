
import streamlit as st
import pandas as pd

from decimal import Decimal

from sqlalchemy import select, and_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.models import Product, ProductVariant

from database.tenant import business_session
from services.page_guard import require_page_context


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Products | VYNTORA",
    page_icon="🛍️",
    layout="wide",
)


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

membership = require_page_context()

user = membership.user
business = membership.business
role = membership.role

BUSINESS_ID = business.id

# Only owners and managers can create products.
CAN_MANAGE_PRODUCTS = role in ("owner", "manager")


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

st.title("🛍️ Product Management")

st.caption(
    f"Business: {business.name} | "
    f"Account: {user.email} | "
    f"Role: {role.title()}"
)

st.write(
    "Add garments, manage product variants, "
    "and view your saved products."
)

st.divider()


# ============================================================
# ADD NEW PRODUCT
# ============================================================

st.subheader("Add New Product")


if not CAN_MANAGE_PRODUCTS:

    st.info(
        "You have read-only access to product management. "
        "Contact your business owner or manager to add products."
    )

else:

    with st.form("add_product_form", clear_on_submit=True):

        name = st.text_input(
            "Product Name *",
            placeholder="Example: Cotton Kurti",
        )

        col1, col2 = st.columns(2)

        with col1:

            category = st.selectbox(
                "Category *",
                [
                    "Kurtis",
                    "Sarees",
                    "Tops",
                    "Shirts",
                    "Jeans",
                    "Trousers",
                    "Dresses",
                    "Ethnic Wear",
                    "Other",
                ],
            )

            brand = st.text_input(
                "Brand",
                placeholder="Example: Local Brand",
            )

            size = st.selectbox(
                "Size *",
                [
                    "One Size",
                    "XS",
                    "S",
                    "M",
                    "L",
                    "XL",
                    "XXL",
                    "3XL",
                    "Free Size",
                ],
            )

        with col2:

            color = st.text_input(
                "Colour *",
                placeholder="Example: Black",
            )

            sku = st.text_input(
                "SKU *",
                placeholder="Example: KUR-BLK-M-001",
            )

            purchase_price = st.number_input(
                f"Purchase Price ({currency_symbol}) *",
                min_value=0.0,
                value=100.0,
                step=10.0,
            )

            selling_price = st.number_input(
                f"Selling Price ({currency_symbol}) *",
                min_value=0.0,
                value=150.0,
                step=10.0,
            )

        col3, col4 = st.columns(2)

        with col3:

            stock_quantity = st.number_input(
                "Opening Stock Quantity *",
                min_value=0,
                value=0,
                step=1,
            )

        with col4:

            low_stock_threshold = st.number_input(
                "Low Stock Alert Threshold",
                min_value=0,
                value=5,
                step=1,
            )

        description = st.text_area(
            "Description"
        )

        submitted = st.form_submit_button(
            "Save Product",
            type="primary",
            use_container_width=True,
        )

        if submitted:

            # ------------------------------------------------
            # INPUT VALIDATION
            # ------------------------------------------------

            if not name.strip():

                st.error("Please enter a product name.")

            elif not color.strip():

                st.error("Please enter a colour.")

            elif not sku.strip():

                st.error("Please enter a unique SKU.")

            elif selling_price < purchase_price:

                st.warning(
                    "The selling price is below the purchase price. "
                    "Check the prices before saving."
                )

            else:

                try:

                    # ----------------------------------------
                    # TENANT-AWARE DATABASE TRANSACTION
                    # ----------------------------------------

                    with business_session(BUSINESS_ID) as session:

                        # CREATE PRODUCT

                        product = Product(
                            business_id=BUSINESS_ID,
                            name=name.strip(),
                            category=category,
                            brand=brand.strip() or None,
                            description=description.strip() or None,
                        )

                        session.add(product)

                        session.flush()

                        # CREATE PRODUCT VARIANT

                        variant = ProductVariant(
                            business_id=BUSINESS_ID,
                            product_id=product.id,
                            sku=sku.strip(),
                            size=size,
                            color=color.strip(),
                            purchase_price=Decimal(
                                str(purchase_price)
                            ),
                            selling_price=Decimal(
                                str(selling_price)
                            ),
                            quantity=int(stock_quantity),
                            stock_quantity=int(stock_quantity),
                            low_stock_threshold=int(
                                low_stock_threshold
                            ),
                        )

                        session.add(variant)

                    # Transaction commits automatically
                    # when business_session exits successfully.

                    st.success(
                        f"Product '{name.strip()}' "
                        "saved successfully!"
                    )

                except IntegrityError as error:

                    error_message = str(error.orig).lower()

                    if (
                        "uq_variant_business_product_color_size"
                        in error_message
                    ):

                        st.error(
                            "This product already has a variant "
                            "with the same size and colour."
                        )

                    elif (
                        "uq_product_variants_business_sku"
                        in error_message
                        or "sku" in error_message
                    ):

                        st.error(
                            "This SKU already exists in your business. "
                            "Please enter a unique SKU."
                        )

                    else:

                        st.error(
                            "The product could not be saved because "
                            "of a database constraint."
                        )

                except SQLAlchemyError:

                    st.error(
                        "A database error occurred while saving "
                        "the product."
                    )

                except Exception:

                    st.error(
                        "An unexpected error occurred."
                    )


# ============================================================
# DISPLAY SAVED PRODUCTS
# ============================================================

st.divider()

st.subheader("Saved Products")


try:

    # --------------------------------------------------------
    # TENANT-AWARE DATABASE QUERY
    # --------------------------------------------------------

    with business_session(BUSINESS_ID) as session:

        statement = (
            select(Product, ProductVariant)
            .join(
                ProductVariant,
                and_(
                    Product.id == ProductVariant.product_id,
                    Product.business_id == ProductVariant.business_id,
                ),
            )
            .where(
                Product.business_id == BUSINESS_ID,
                ProductVariant.business_id == BUSINESS_ID,
                Product.is_active.is_(True),
                ProductVariant.is_active.is_(True),
            )
            .order_by(Product.id.desc())
        )

        results = session.execute(statement).all()

        # ----------------------------------------------------
        # EXTRACT DATA WHILE SESSION IS ACTIVE
        # ----------------------------------------------------

        rows = []

        for product, variant in results:

            rows.append(
                {
                    "Product ID": product.id,
                    "Product Name": product.name,
                    "Category": product.category,
                    "Brand": product.brand or "-",
                    "SKU": variant.sku,
                    "Size": variant.size,
                    "Colour": variant.color,
                    f"Purchase Price ({currency_symbol})": float(
                        variant.purchase_price
                    ),
                    f"Selling Price ({currency_symbol})": float(
                        variant.selling_price
                    ),
                    "Stock": variant.stock_quantity,
                    "Low Stock Threshold": (
                        variant.low_stock_threshold
                    ),
                }
            )

    # --------------------------------------------------------
    # DISPLAY DATA AFTER SESSION CLOSES
    # --------------------------------------------------------

    if rows:

        dataframe = pd.DataFrame(rows)

        # ----------------------------------------------------
        # SEARCH
        # ----------------------------------------------------

        search = st.text_input(
            "Search by product name, category, SKU, or colour",
            placeholder="Type to search...",
        )

        if search.strip():

            search_lower = search.strip().lower()

            mask = dataframe.apply(
                lambda row: row.astype(str)
                .str.lower()
                .str.contains(
                    search_lower,
                    regex=False,
                )
                .any(),
                axis=1,
            )

            dataframe = dataframe[mask]

        # ----------------------------------------------------
        # DISPLAY
        # ----------------------------------------------------

        st.dataframe(
            dataframe,
            width="stretch",
            hide_index=True,
        )

        st.caption(
            f"Showing {len(dataframe)} product variant(s)."
        )

        # ----------------------------------------------------
        # LOW STOCK ALERTS
        # ----------------------------------------------------

        low_stock_items = dataframe[
            dataframe["Stock"]
            <= dataframe["Low Stock Threshold"]
        ]

        if not low_stock_items.empty:

            st.warning(
                f"{len(low_stock_items)} displayed variant(s) "
                "are at or below their low-stock threshold."
            )

    else:

        st.info(
            "No products have been added yet. "
            "Use the form above to add your first garment."
        )


except SQLAlchemyError as error:

    st.error(
        "Could not load products from the database."
    )

    with st.expander("Technical error details"):
        st.code(str(error))
