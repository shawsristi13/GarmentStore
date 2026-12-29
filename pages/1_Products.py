import logging

import pandas as pd
import streamlit as st

from ui.cards import render_table_cards


from ui.mobile import inject_mobile_styles
from services.page_guard import require_page_context
from services.catalog import format_variant_attributes, format_custom_attributes_for_input

from services.products import (
    create_product,
    add_variant,
    get_products,
    get_active_products,
    get_product_details,
    get_active_variants,
    update_product,
    update_variant,
    ProductServiceError,
    ProductValidationError,
    ProductAuthorizationError,
    ProductAlreadyExistsError,
    deactivate_product,
    deactivate_variant,
)


logger = logging.getLogger(__name__)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Products | VYNTORA",
    page_icon="🛍️",
    layout="wide",
)

inject_mobile_styles()


# ============================================================
# CONSTANTS
# ============================================================


CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

membership = require_page_context()

user = membership.user
business = membership.business
role = membership.role

BUSINESS_ID = business.id

CAN_MANAGE_PRODUCTS = role in ("owner", "manager")


# ============================================================
# CURRENCY CONFIGURATION
# ============================================================

currency_symbol = CURRENCY_SYMBOLS.get(
    business.currency,
    business.currency + " ",
)


# ============================================================
# REUSABLE UI HELPERS
# ============================================================

def show_service_error(error):
    """
    Display expected service errors without exposing
    database exception details.
    """

    if isinstance(error, ProductValidationError):
        st.warning(str(error))

    elif isinstance(error, ProductAlreadyExistsError):
        st.error(str(error))

    elif isinstance(error, ProductAuthorizationError):
        st.error(
            "You are not authorized to perform this operation."
        )

    elif isinstance(error, ProductServiceError):
        st.error(
            "The operation could not be completed. "
            "Please try again later."
        )

    else:
        logger.exception(
            "Unexpected product management error.",
            exc_info=error,
        )

        st.error(
            "An unexpected error occurred. "
            "Please try again later."
        )


def get_product_lookup(products):
    """
    Create product selection labels containing product IDs.

    IDs are included because different products can have
    identical names.
    """

    return {
        product["id"]: (
            f'{product["name"]} '
            f'({product["category"]}) '
            f'— ID: {product["id"]}'
        )
        for product in products
    }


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
    "Create products, manage variants, update pricing "
    "and monitor your inventory."
)

st.divider()


# ============================================================
# SECTION 1: ADD NEW PRODUCT
# ============================================================

st.subheader("➕ Add New Product")

st.caption(
    "Create an industry-independent product. Add optional variant attributes "
    "such as size, colour, model, storage, material or packaging."
)

if not CAN_MANAGE_PRODUCTS:

    st.info(
        "You have read-only access to product management. "
        "Contact your business owner or manager to add products."
    )

else:

    with st.form(
        "add_product_form",
        clear_on_submit=True,
    ):

        name = st.text_input(
            "Product Name *",
            placeholder="Example: Cotton Kurti",
        )

        col1, col2 = st.columns(2)

        with col1:

            category = st.text_input(
                "Category *",
                placeholder="Electronics, Grocery, Clothing, Furniture...",
            )

            brand = st.text_input(
                "Brand",
                placeholder="Example: Local Brand",
            )

            size = st.text_input(
                "Variant Option 1 (optional)",
                placeholder="M, 128 GB, 1 Litre...",
            )

        with col2:

            color = st.text_input(
                "Variant Option 2 (optional)",
                placeholder="Black, Model A15...",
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
                format="%.2f",
            )

            selling_price = st.number_input(
                f"Selling Price ({currency_symbol}) *",
                min_value=0.0,
                value=150.0,
                step=10.0,
                format="%.2f",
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

        attributes_text = st.text_area(
            "Additional variant attributes (optional)",
            placeholder="Storage: 128 GB\nMaterial: Stainless Steel\nWarranty: 1 year",
            help="Enter one attribute per line using Key: Value format.",
        )

        unit_of_measure = st.text_input(
            "Unit of measure",
            value="piece",
            placeholder="piece, box, bottle, kg, litre...",
        )

        st.caption(
            "Current inventory and transaction quantities are whole numbers. "
            "Fractional quantities (for example, 0.5 kg) are not supported in this release."
        )

        description = st.text_area(
            "Description",
            placeholder="Enter product details...",
        )

        product_submitted = st.form_submit_button(
            "Save Product",
            type="primary",
            use_container_width=True,
        )

    # --------------------------------------------------------
    # PROCESS PRODUCT CREATION
    # --------------------------------------------------------

    if product_submitted:

        try:

            result = create_product(
                business_id=BUSINESS_ID,
                name=name,
                category=category,
                brand=brand,
                description=description,
                sku=sku,
                size=size,
                color=color,
                purchase_price=purchase_price,
                selling_price=selling_price,
                opening_stock=stock_quantity,
                low_stock_threshold=low_stock_threshold,
                attributes=attributes_text,
                unit_of_measure=unit_of_measure,
            )

            st.success(
                f"Product '{name.strip()}' saved successfully!"
            )

            st.caption(
                f"Product ID: {result['product_id']} | "
                f"Variant ID: {result['variant_id']}"
            )

        except (
            ProductValidationError,
            ProductAlreadyExistsError,
            ProductAuthorizationError,
            ProductServiceError,
        ) as error:

            show_service_error(error)

        except Exception:

            logger.exception(
                "Unexpected error during product creation."
            )

            st.error(
                "An unexpected error occurred while creating the product."
            )


# ============================================================
# SECTION 2: ADD VARIANT TO EXISTING PRODUCT
# ============================================================

st.divider()

st.subheader("➕ Add Variant to Existing Product")

st.caption(
    "Add another sellable variant with optional industry-specific attributes."
)

if not CAN_MANAGE_PRODUCTS:

    st.info(
        "Only owners and managers can add product variants."
    )

else:

    try:

        available_products = get_active_products(BUSINESS_ID)

        if not available_products:

            st.info(
                "No active products available. "
                "Create your first product above."
            )

        else:

            product_lookup = get_product_lookup(
                available_products
            )

            with st.form(
                "add_existing_variant_form",
                clear_on_submit=True,
            ):

                selected_product_id = st.selectbox(
                    "Select Existing Product *",
                    options=list(product_lookup.keys()),
                    format_func=lambda product_id: (
                        product_lookup[product_id]
                    ),
                )

                col1, col2 = st.columns(2)

                with col1:

                    variant_sku = st.text_input(
                        "Variant SKU *",
                        placeholder="Example: KUR-BLU-L-002",
                    )

                    variant_size = st.text_input(
                        "Variant Option 1 (optional)",
                        placeholder="M, 128 GB, 1 Litre...",
                    )

                    variant_color = st.text_input(
                        "Variant Option 2 (optional)",
                        placeholder="Black, Model A15...",
                    )

                with col2:

                    variant_purchase_price = st.number_input(
                        f"Purchase Price ({currency_symbol}) *",
                        min_value=0.0,
                        value=100.0,
                        step=10.0,
                        format="%.2f",
                    )

                    variant_selling_price = st.number_input(
                        f"Selling Price ({currency_symbol}) *",
                        min_value=0.0,
                        value=150.0,
                        step=10.0,
                        format="%.2f",
                    )

                col3, col4 = st.columns(2)

                with col3:

                    variant_opening_stock = st.number_input(
                        "Opening Stock Quantity *",
                        min_value=0,
                        value=0,
                        step=1,
                    )

                with col4:

                    variant_low_stock = st.number_input(
                        "Low Stock Threshold",
                        min_value=0,
                        value=5,
                        step=1,
                    )

                variant_attributes_text = st.text_area(
                    "Additional variant attributes (optional)",
                    placeholder="Storage: 256 GB\nWarranty: 2 years",
                    help="Enter one attribute per line using Key: Value format.",
                )

                variant_unit_of_measure = st.text_input(
                    "Unit of measure",
                    value="piece",
                    key="new_variant_unit_of_measure",
                )

                variant_submitted = st.form_submit_button(
                    "Add Variant",
                    type="primary",
                    use_container_width=True,
                )

            # ------------------------------------------------
            # PROCESS VARIANT CREATION
            # ------------------------------------------------

            if variant_submitted:

                result = add_variant(
                    business_id=BUSINESS_ID,
                    product_id=selected_product_id,
                    sku=variant_sku,
                    size=variant_size,
                    color=variant_color,
                    purchase_price=variant_purchase_price,
                    selling_price=variant_selling_price,
                    opening_stock=variant_opening_stock,
                    low_stock_threshold=variant_low_stock,
                    attributes=variant_attributes_text,
                    unit_of_measure=variant_unit_of_measure,
                )

                st.success(
                    f"Variant successfully added to "
                    f"'{result['product_name']}'."
                )

                st.caption(
                    f"Product ID: {result['product_id']} | "
                    f"Variant ID: {result['variant_id']}"
                )

    except (
        ProductValidationError,
        ProductAlreadyExistsError,
        ProductAuthorizationError,
        ProductServiceError,
    ) as error:

        show_service_error(error)

    except Exception:

        logger.exception(
            "Unexpected error during variant creation."
        )

        st.error(
            "An unexpected error occurred while adding the variant."
        )


# ============================================================
# SECTION 3: EDIT EXISTING PRODUCT
# ============================================================

st.divider()

st.subheader("✏️ Edit Existing Product")

st.caption(
    "Update the name, category, brand and description "
    "of an existing product."
)

if not CAN_MANAGE_PRODUCTS:

    st.info(
        "Only owners and managers can edit products."
    )

else:

    try:

        editable_products = get_active_products(BUSINESS_ID)

        if not editable_products:

            st.info(
                "No active products are available for editing."
            )

        else:

            product_lookup = get_product_lookup(
                editable_products
            )

            selected_edit_product = st.selectbox(
                "Select Product to Edit",
                options=list(product_lookup.keys()),
                format_func=lambda product_id: (
                    product_lookup[product_id]
                ),
                key="edit_product_selector",
            )

            product_details = get_product_details(
                BUSINESS_ID,
                selected_edit_product,
            )

            with st.form("edit_product_form"):

                edited_name = st.text_input(
                    "Product Name *",
                    value=product_details["name"],
                )

                edited_category = st.text_input(
                    "Category *",
                    value=product_details["category"],
                )

                edited_brand = st.text_input(
                    "Brand",
                    value=product_details["brand"],
                )

                edited_description = st.text_area(
                    "Description",
                    value=product_details["description"],
                )

                edit_product_submitted = st.form_submit_button(
                    "Update Product",
                    type="primary",
                    use_container_width=True,
                )

            if edit_product_submitted:

                result = update_product(
                    business_id=BUSINESS_ID,
                    product_id=selected_edit_product,
                    name=edited_name,
                    category=edited_category,
                    brand=edited_brand,
                    description=edited_description,
                )

                st.success(
                    f"Product '{result['product_name']}' "
                    "updated successfully."
                )

                st.rerun()

    except (
        ProductValidationError,
        ProductAlreadyExistsError,
        ProductAuthorizationError,
        ProductServiceError,
    ) as error:

        show_service_error(error)

    except Exception:

        logger.exception(
            "Unexpected error while editing product."
        )

        st.error(
            "An unexpected error occurred while editing the product."
        )


# ============================================================
# SECTION 4: EDIT PRODUCT VARIANT
# ============================================================

st.divider()

st.subheader("✏️ Edit Product Variant")

st.caption(
    "Update SKU, size, colour, pricing and low-stock threshold. "
    "Stock quantities must be changed through Inventory Management."
)

if not CAN_MANAGE_PRODUCTS:

    st.info(
        "Only owners and managers can edit product variants."
    )

else:

    try:

        editable_products = get_active_products(BUSINESS_ID)

        if not editable_products:

            st.info(
                "No active products are available."
            )

        else:

            product_lookup = get_product_lookup(
                editable_products
            )

            selected_variant_product = st.selectbox(
                "Select Product",
                options=list(product_lookup.keys()),
                format_func=lambda product_id: (
                    product_lookup[product_id]
                ),
                key="variant_edit_product_selector",
            )

            editable_variants = get_active_variants(
                BUSINESS_ID,
                selected_variant_product,
            )

            if not editable_variants:

                st.info(
                    "This product has no active variants."
                )

            else:

                variant_lookup = {
                    variant["id"]: (
                        f'{variant["sku"]} | '
                        f'{format_variant_attributes(variant.get("attributes"), variant.get("size"), variant.get("color"), variant.get("unit_of_measure"))}'
                    )
                    for variant in editable_variants
                }

                selected_variant_id = st.selectbox(
                    "Select Variant",
                    options=list(variant_lookup.keys()),
                    format_func=lambda variant_id: (
                        variant_lookup[variant_id]
                    ),
                    key="variant_edit_selector",
                )

                variant_details = next(
                    variant
                    for variant in editable_variants
                    if variant["id"] == selected_variant_id
                )

                with st.form("edit_variant_form"):

                    edited_sku = st.text_input(
                        "SKU *",
                        value=variant_details["sku"],
                    )

                    col1, col2 = st.columns(2)

                    with col1:

                        edited_size = st.text_input(
                            "Variant Option 1 (optional)",
                            value=variant_details["size"] or "",
                        )

                        edited_color = st.text_input(
                            "Variant Option 2 (optional)",
                            value=variant_details["color"] or "",
                        )

                    with col2:

                        edited_purchase_price = st.number_input(
                            f"Purchase Price ({currency_symbol}) *",
                            min_value=0.0,
                            value=float(
                                variant_details["purchase_price"]
                            ),
                            step=10.0,
                            format="%.2f",
                        )

                        edited_selling_price = st.number_input(
                            f"Selling Price ({currency_symbol}) *",
                            min_value=0.0,
                            value=float(
                                variant_details["selling_price"]
                            ),
                            step=10.0,
                            format="%.2f",
                        )

                    edited_attributes_text = st.text_area(
                        "Additional variant attributes (optional)",
                        value=format_custom_attributes_for_input(
                            variant_details.get("attributes"),
                            variant_details.get("size"),
                            variant_details.get("color"),
                        ),
                        placeholder="Storage: 256 GB\nWarranty: 2 years",
                    )

                    edited_unit_of_measure = st.text_input(
                        "Unit of measure",
                        value=variant_details.get("unit_of_measure") or "piece",
                    )

                    edited_threshold = st.number_input(
                        "Low Stock Threshold",
                        min_value=0,
                        value=int(
                            variant_details["low_stock_threshold"]
                        ),
                        step=1,
                    )

                    st.info(
                        f"Current stock: "
                        f"{variant_details['quantity']} units. "
                        "Stock cannot be changed in this form."
                    )

                    edit_variant_submitted = st.form_submit_button(
                        "Update Variant",
                        type="primary",
                        use_container_width=True,
                    )

                if edit_variant_submitted:

                    result = update_variant(
                        business_id=BUSINESS_ID,
                        variant_id=selected_variant_id,
                        sku=edited_sku,
                        size=edited_size,
                        color=edited_color,
                        purchase_price=edited_purchase_price,
                        selling_price=edited_selling_price,
                        low_stock_threshold=edited_threshold,
                        attributes=edited_attributes_text,
                        unit_of_measure=edited_unit_of_measure,
                    )

                    st.success(
                        f"Variant '{result['sku']}' "
                        "updated successfully."
                    )

                    st.rerun()

    except (
        ProductValidationError,
        ProductAlreadyExistsError,
        ProductAuthorizationError,
        ProductServiceError,
    ) as error:

        show_service_error(error)

    except Exception:

        logger.exception(
            "Unexpected error while editing product variant."
        )

        st.error(
            "An unexpected error occurred while editing the variant."
        )


# ============================================================
# SECTION: DEACTIVATE PRODUCT VARIANT
# ============================================================

st.divider()

st.subheader("Deactivate Product Variant")

st.warning(
    "A variant can only be deactivated when its stock is zero. "
    "Historical transactions will be preserved."
)

if CAN_MANAGE_PRODUCTS:

    try:

        active_products = get_active_products(BUSINESS_ID)

        if active_products:

            lookup = get_product_lookup(active_products)

            selected_product = st.selectbox(
                "Select Product",
                options=list(lookup.keys()),
                format_func=lambda product_id: lookup[product_id],
                key="deactivate_variant_product",
            )

            active_variants = get_active_variants(
                BUSINESS_ID,
                selected_product,
            )

            if active_variants:

                variant_lookup = {
                    v["id"]: (
                        f'{v["sku"]} | '
                        f'{format_variant_attributes(v.get("attributes"), v.get("size"), v.get("color"), v.get("unit_of_measure"))}'
                    )
                    for v in active_variants
                }

                with st.form("deactivate_variant_form"):

                    selected_variant = st.selectbox(
                        "Select Variant",
                        options=list(variant_lookup.keys()),
                        format_func=lambda variant_id: (
                            variant_lookup[variant_id]
                        ),
                    )

                    confirmed = st.checkbox(
                        "I confirm that I want to deactivate this variant."
                    )

                    submitted = st.form_submit_button(
                        "Deactivate Variant",
                        type="secondary",
                        use_container_width=True,
                    )

                if submitted:

                    if not confirmed:
                        st.warning("Please confirm the operation.")

                    else:

                        result = deactivate_variant(
                            BUSINESS_ID,
                            selected_variant,
                        )

                        st.success(result["message"])
                        st.rerun()

            else:
                st.info("This product has no active variants.")

        else:
            st.info("No active products available.")

    except (
        ProductValidationError,
        ProductAlreadyExistsError,
        ProductAuthorizationError,
        ProductServiceError,
    ) as error:

        show_service_error(error)

    except Exception:

        logger.exception("Variant deactivation failed.")
        st.error("Could not deactivate the variant.")

else:

    st.info("Only owners and managers can deactivate variants.")


# ============================================================
# SECTION: DEACTIVATE PRODUCT
# ============================================================

st.divider()

st.subheader("Deactivate Entire Product")

st.warning(
    "This operation deactivates the product and all its variants. "
    "It is allowed only when every variant has zero stock."
)

if CAN_MANAGE_PRODUCTS:

    try:

        active_products = get_active_products(BUSINESS_ID)

        if active_products:

            product_lookup = get_product_lookup(active_products)

            with st.form("deactivate_product_form"):

                selected_product = st.selectbox(
                    "Select Product to Deactivate",
                    options=list(product_lookup.keys()),
                    format_func=lambda product_id: (
                        product_lookup[product_id]
                    ),
                )

                confirmed = st.checkbox(
                    "I understand that the product and all its "
                    "variants will become inactive."
                )

                submitted = st.form_submit_button(
                    "Deactivate Product",
                    type="secondary",
                    use_container_width=True,
                )

            if submitted:

                if not confirmed:
                    st.warning("Please confirm the operation.")

                else:

                    result = deactivate_product(
                        BUSINESS_ID,
                        selected_product,
                    )

                    st.success(
                        result["message"]
                    )

                    st.caption(
                        f"Variants deactivated: "
                        f"{result['deactivated_variants']}"
                    )

                    st.rerun()

        else:

            st.info("No active products available.")

    except (
        ProductValidationError,
        ProductAlreadyExistsError,
        ProductAuthorizationError,
        ProductServiceError,
    ) as error:

        show_service_error(error)

    except Exception:

        logger.exception("Product deactivation failed.")
        st.error("Could not deactivate the product.")

else:

    st.info("Only owners and managers can deactivate products.")

# ============================================================
# SECTION 5: SAVED PRODUCTS
# ============================================================

st.divider()

st.subheader("📦 Saved Products")

try:

    rows = get_products(BUSINESS_ID)

    if rows:

        dataframe = pd.DataFrame(rows)

        # ----------------------------------------------------
        # CURRENCY LABELS
        # ----------------------------------------------------

        dataframe = dataframe.rename(
            columns={
                "Purchase Price": (
                    f"Purchase Price ({currency_symbol})"
                ),
                "Selling Price": (
                    f"Selling Price ({currency_symbol})"
                ),
            }
        )

        # ----------------------------------------------------
        # SEARCH
        # ----------------------------------------------------

        search = st.text_input(
            "Search by product name, category, SKU or attributes",
            placeholder="Type to search...",
            key="product_search",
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

        render_table_cards(
            dataframe,
            key="1_Products_table_1",
        )

        st.caption(
            f"Showing {len(dataframe)} product variant(s)."
        )

        # ----------------------------------------------------
        # LOW-STOCK ALERTS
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
            "No active products have been added yet. "
            "Use the form above to add your first product."
        )

except (
    ProductValidationError,
    ProductAlreadyExistsError,
    ProductAuthorizationError,
    ProductServiceError,
) as error:

    show_service_error(error)

except Exception:

    logger.exception(
        "Unexpected error while loading saved products."
    )

    st.error(
        "Could not load products. Please try again later."
    )