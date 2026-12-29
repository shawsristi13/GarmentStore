import logging

from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.models import Product, ProductVariant, InventoryMovement
from database.tenant import business_session
from services.session_context import require_business_membership
from services.catalog import parse_variant_attributes, format_variant_attributes


logger = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

ALLOWED_PRODUCT_ROLES = {"owner", "manager"}



# ============================================================
# CUSTOM EXCEPTIONS
# ============================================================

class ProductServiceError(Exception):
    """Base exception for product service operations."""


class ProductValidationError(ProductServiceError):
    """Raised when product input is invalid."""


class ProductAuthorizationError(ProductServiceError):
    """Raised when the user cannot perform the requested operation."""


class ProductAlreadyExistsError(ProductServiceError):
    """Raised when a duplicate product variant or SKU is detected."""


# ============================================================
# AUTHORIZATION
# ============================================================

def _get_authorized_membership(business_id, allowed_roles=None):

    try:
        membership = require_business_membership(business_id)

    except Exception as error:
        logger.warning(
            "Product operation rejected during membership validation."
        )
        raise ProductAuthorizationError(
            "You do not have access to this business."
        ) from error

    if str(membership.business.id) != str(business_id):
        raise ProductAuthorizationError(
            "Business access validation failed."
        )

    if allowed_roles is not None:

        if membership.role not in allowed_roles:
            raise ProductAuthorizationError(
                "You do not have permission to manage products."
            )

    return membership


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_text(value, field_name, required=False, max_length=None):

    if value is None:
        value = ""

    if not isinstance(value, str):
        raise ProductValidationError(
            f"{field_name} must be text."
        )

    value = value.strip()

    if required and not value:
        raise ProductValidationError(
            f"{field_name} is required."
        )

    if max_length is not None and len(value) > max_length:
        raise ProductValidationError(
            f"{field_name} cannot exceed {max_length} characters."
        )

    return value or None


def _validate_decimal(value, field_name):

    try:
        amount = Decimal(str(value))

    except (InvalidOperation, TypeError, ValueError):
        raise ProductValidationError(
            f"{field_name} must be a valid number."
        )

    if not amount.is_finite():
        raise ProductValidationError(
            f"{field_name} must be a finite number."
        )

    if amount < 0:
        raise ProductValidationError(
            f"{field_name} cannot be negative."
        )

    if amount.as_tuple().exponent < -2:
        raise ProductValidationError(
            f"{field_name} cannot have more than two decimal places."
        )

    if amount > Decimal("9999999999.99"):
        raise ProductValidationError(
            f"{field_name} exceeds the allowed amount."
        )

    return amount.quantize(Decimal("0.01"))


def _validate_nonnegative_integer(value, field_name):

    if isinstance(value, bool):
        raise ProductValidationError(
            f"{field_name} must be a whole number."
        )

    if isinstance(value, int):
        number = value

    elif isinstance(value, str) and value.isdigit():
        number = int(value)

    else:
        raise ProductValidationError(
            f"{field_name} must be a non-negative whole number."
        )

    if number < 0:
        raise ProductValidationError(
            f"{field_name} cannot be negative."
        )

    return number


def _get_column_max_length(model, column_name):

    column = model.__table__.columns[column_name]
    return getattr(column.type, "length", None)


# ============================================================
# CREATE PRODUCT
# ============================================================

def create_product(
    business_id,
    name,
    category,
    brand,
    description,
    sku,
    size,
    color,
    purchase_price,
    selling_price,
    opening_stock,
    low_stock_threshold=5,
    attributes=None,
    unit_of_measure="piece",
):

    # --------------------------------------------------------
    # AUTHORIZATION
    # --------------------------------------------------------

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES
    )

    # --------------------------------------------------------
    # VALIDATE TEXT INPUTS
    # --------------------------------------------------------

    name = _validate_text(
        name,
        "Product name",
        required=True,
        max_length=_get_column_max_length(Product, "name"),
    )

    category = _validate_text(
        category,
        "Category",
        required=True,
        max_length=_get_column_max_length(Product, "category"),
    )

    brand = _validate_text(
        brand,
        "Brand",
        max_length=_get_column_max_length(Product, "brand"),
    )

    description = _validate_text(
        description,
        "Description",
        max_length=_get_column_max_length(Product, "description"),
    )

    sku = _validate_text(
        sku,
        "SKU",
        required=True,
        max_length=_get_column_max_length(ProductVariant, "sku"),
    )

    size = _validate_text(
        size,
        "Size",
        required=False,
        max_length=_get_column_max_length(ProductVariant, "size"),
    )

    color = _validate_text(
        color,
        "Colour",
        required=False,
        max_length=_get_column_max_length(ProductVariant, "color"),
    )

    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    if size:
        existing_size = attributes.get("size")
        if existing_size and existing_size.casefold() != size.casefold():
            raise ProductValidationError(
                "Size is specified twice with different values. "
                "Use the Size / Option field or the additional attributes field, not both."
            )
        attributes["size"] = size
    if color:
        existing_color = attributes.get("color")
        if existing_color and existing_color.casefold() != color.casefold():
            raise ProductValidationError(
                "Colour / Model is specified twice with different values. "
                "Use the Colour / Model field or the additional attributes field, not both."
            )
        attributes["color"] = color
    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    unit_of_measure = _validate_text(
        unit_of_measure,
        "Unit of measure",
        required=True,
        max_length=_get_column_max_length(ProductVariant, "unit_of_measure"),
    ).lower()

    # --------------------------------------------------------
    # VALIDATE NUMERIC INPUTS
    # --------------------------------------------------------

    purchase_price = _validate_decimal(
        purchase_price,
        "Purchase price"
    )

    selling_price = _validate_decimal(
        selling_price,
        "Selling price"
    )

    opening_stock = _validate_nonnegative_integer(
        opening_stock,
        "Opening stock"
    )

    low_stock_threshold = _validate_nonnegative_integer(
        low_stock_threshold,
        "Low stock threshold"
    )

    if selling_price < purchase_price:
        raise ProductValidationError(
            "Selling price is below purchase price."
        )

    # --------------------------------------------------------
    # DATABASE TRANSACTION
    # --------------------------------------------------------

    try:

        with business_session(business_id) as session:

            # Normalize SKU for consistent storage.
            normalized_sku = sku.upper()

            existing_sku = session.execute(
                select(ProductVariant.id).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.sku == normalized_sku,
                )
            ).scalar_one_or_none()

            if existing_sku is not None:
                raise ProductAlreadyExistsError(
                    "This SKU already exists in your business."
                )

            # Create product.
            product = Product(
                business_id=business_id,
                name=name,
                category=category,
                brand=brand,
                description=description,
            )

            session.add(product)
            session.flush()

            # Create variant.
            variant = ProductVariant(
                business_id=business_id,
                product_id=product.id,
                sku=normalized_sku,
                size=size,
                color=color,
                attributes=attributes,
                unit_of_measure=unit_of_measure,
                purchase_price=purchase_price,
                average_cost=(purchase_price if opening_stock > 0 else None),
                average_cost_status=("estimated" if opening_stock > 0 else "unknown"),
                selling_price=selling_price,
                quantity=opening_stock,
                stock_quantity=opening_stock,
                low_stock_threshold=low_stock_threshold,
            )

            session.add(variant)
            session.flush()

            # ------------------------------------------------
            # RECORD OPENING STOCK
            # ------------------------------------------------

            if opening_stock > 0:

                movement = InventoryMovement(
                    business_id=business_id,
                    variant_id=variant.id,
                    movement_type="OPENING_STOCK",
                    previous_stock=0,
                    change_quantity=opening_stock,
                    new_stock=opening_stock,
                    reason="Initial product stock",
                )

                session.add(movement)

            session.flush()

            product_id = product.id
            variant_id = variant.id

        # Transaction commits when business_session exits.

        return {
            "success": True,
            "product_id": product_id,
            "variant_id": variant_id,
            "message": "Product created successfully.",
        }

    except ProductServiceError:
        raise

    except IntegrityError as error:

        logger.warning(
            "Product creation rejected by database constraint."
        )

        error_message = str(error.orig).lower()

        if "sku" in error_message:
            raise ProductAlreadyExistsError(
                "This SKU already exists in your business."
            ) from error

        if (
            "color_size" in error_message
            or "variant" in error_message
        ):
            raise ProductAlreadyExistsError(
                "A variant with the same attribute combination already exists."
            ) from error

        raise ProductServiceError(
            "The product could not be saved because of a database constraint."
        ) from error

    except SQLAlchemyError as error:

        logger.exception("Database error during product creation.")

        raise ProductServiceError(
            "A database error occurred while creating the product."
        ) from error


# ============================================================
# GET PRODUCTS
# ============================================================

def get_products(business_id):

    _get_authorized_membership(business_id)

    try:

        with business_session(business_id) as session:

            statement = (
                select(Product, ProductVariant)
                .join(
                    ProductVariant,
                    (
                        (Product.id == ProductVariant.product_id)
                        &
                        (Product.business_id == ProductVariant.business_id)
                    ),
                )
                .where(
                    Product.business_id == business_id,
                    ProductVariant.business_id == business_id,
                    Product.is_active.is_(True),
                    ProductVariant.is_active.is_(True),
                )
                .order_by(Product.id.desc())
            )

            results = session.execute(statement).all()

            rows = []

            for product, variant in results:

                rows.append({
                    "Product ID": product.id,
                    "Product Name": product.name,
                    "Category": product.category,
                    "Brand": product.brand or "-",
                    "SKU": variant.sku,
                    "Size": variant.size or (variant.attributes or {}).get("size", "-"),
                    "Colour": variant.color or (variant.attributes or {}).get("color", "-"),
                    "Attributes": format_variant_attributes(
                        variant.attributes, variant.size, variant.color
                    ),
                    "Unit": variant.unit_of_measure,
                    "Purchase Price": float(variant.purchase_price),
                    "Selling Price": float(variant.selling_price),
                    "Stock": variant.stock_quantity,
                    "Low Stock Threshold": variant.low_stock_threshold,
                })

            return rows

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception("Unable to retrieve products.")

        raise ProductServiceError(
            "Could not load products from the database."
        ) from error

# ============================================================
# ADDITIONAL VALIDATION
# ============================================================

def _validate_positive_integer(value, field_name):

    if isinstance(value, bool):
        raise ProductValidationError(
            f"{field_name} must be a positive whole number."
        )

    if isinstance(value, int):
        number = value

    elif isinstance(value, str) and value.isdigit():
        number = int(value)

    else:
        raise ProductValidationError(
            f"{field_name} must be a positive whole number."
        )

    if number <= 0:
        raise ProductValidationError(
            f"{field_name} must be greater than zero."
        )

    return number


# ============================================================
# GET ACTIVE PRODUCTS FOR VARIANT MANAGEMENT
# ============================================================

def get_active_products(business_id):

    _get_authorized_membership(business_id)

    try:

        with business_session(business_id) as session:

            statement = (
                select(Product)
                .where(
                    Product.business_id == business_id,
                    Product.is_active.is_(True),
                )
                .order_by(Product.name.asc())
            )

            products = session.execute(
                statement
            ).scalars().all()

            return [
                {
                    "id": product.id,
                    "name": product.name,
                    "category": product.category,
                }
                for product in products
            ]

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Unable to retrieve active products."
        )

        raise ProductServiceError(
            "Could not load products."
        ) from error


# ============================================================
# ADD VARIANT TO EXISTING PRODUCT
# ============================================================

def add_variant(
    business_id,
    product_id,
    sku,
    size,
    color,
    purchase_price,
    selling_price,
    opening_stock=0,
    low_stock_threshold=5,
    attributes=None,
    unit_of_measure="piece",
):

    # --------------------------------------------------------
    # 1. AUTHORIZATION
    # --------------------------------------------------------

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES,
    )

    # --------------------------------------------------------
    # 2. VALIDATE PRODUCT ID
    # --------------------------------------------------------

    product_id = _validate_positive_integer(
        product_id,
        "Product ID",
    )

    # --------------------------------------------------------
    # 3. VALIDATE TEXT
    # --------------------------------------------------------

    sku = _validate_text(
        sku,
        "SKU",
        required=True,
        max_length=60,
    )

    size = _validate_text(
        size,
        "Size",
        required=False,
        max_length=30,
    )

    color = _validate_text(
        color,
        "Colour",
        required=False,
        max_length=50,
    )

    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    if size:
        existing_size = attributes.get("size")
        if existing_size and existing_size.casefold() != size.casefold():
            raise ProductValidationError(
                "Size is specified twice with different values. "
                "Use the Size / Option field or the additional attributes field, not both."
            )
        attributes["size"] = size
    if color:
        existing_color = attributes.get("color")
        if existing_color and existing_color.casefold() != color.casefold():
            raise ProductValidationError(
                "Colour / Model is specified twice with different values. "
                "Use the Colour / Model field or the additional attributes field, not both."
            )
        attributes["color"] = color
    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    unit_of_measure = _validate_text(
        unit_of_measure,
        "Unit of measure",
        required=True,
        max_length=30,
    ).lower()

    # --------------------------------------------------------
    # 4. VALIDATE PRICES
    # --------------------------------------------------------

    purchase_price = _validate_decimal(
        purchase_price,
        "Purchase price",
    )

    selling_price = _validate_decimal(
        selling_price,
        "Selling price",
    )

    if selling_price < purchase_price:
        raise ProductValidationError(
            "Selling price is below purchase price."
        )

    # --------------------------------------------------------
    # 5. VALIDATE STOCK
    # --------------------------------------------------------

    opening_stock = _validate_nonnegative_integer(
        opening_stock,
        "Opening stock",
    )

    low_stock_threshold = _validate_nonnegative_integer(
        low_stock_threshold,
        "Low stock threshold",
    )

    normalized_sku = sku.upper()

    # --------------------------------------------------------
    # 6. DATABASE TRANSACTION
    # --------------------------------------------------------

    try:

        with business_session(business_id) as session:

            # Confirm the selected product belongs to this
            # business and is active.

            product = session.execute(
                select(Product.id, Product.name).where(
                    Product.business_id == business_id,
                    Product.id == product_id,
                    Product.is_active.is_(True),
                )
            ).one_or_none()

            if product is None:
                raise ProductValidationError(
                    "Product not found or inactive."
                )

            # Check duplicate SKU within this business.

            existing_sku = session.execute(
                select(ProductVariant.id).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.sku == normalized_sku,
                )
            ).scalar_one_or_none()

            if existing_sku is not None:
                raise ProductAlreadyExistsError(
                    "This SKU already exists in your business."
                )

            # Check duplicate size and colour combination
            # for the selected product.

            existing_variant = None
            if size and color:
                existing_variant = session.execute(
                    select(ProductVariant.id).where(
                        ProductVariant.business_id == business_id,
                        ProductVariant.product_id == product_id,
                        ProductVariant.size == size,
                        ProductVariant.color == color,
                    )
                ).scalar_one_or_none()

            if existing_variant is not None:
                raise ProductAlreadyExistsError(
                    "This product already has a variant "
                    "with the same size and colour."
                )

            existing_attributes = session.execute(
                select(ProductVariant.id).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.product_id == product_id,
                    ProductVariant.attributes == attributes,
                )
            ).scalar_one_or_none()

            if existing_attributes is not None:
                raise ProductAlreadyExistsError(
                    "This product already has a variant with the same attributes."
                )

            # Create new variant.

            variant = ProductVariant(
                business_id=business_id,
                product_id=product_id,
                sku=normalized_sku,
                size=size,
                color=color,
                attributes=attributes,
                unit_of_measure=unit_of_measure,
                purchase_price=purchase_price,
                average_cost=(purchase_price if opening_stock > 0 else None),
                average_cost_status=("estimated" if opening_stock > 0 else "unknown"),
                selling_price=selling_price,
                quantity=opening_stock,
                stock_quantity=opening_stock,
                low_stock_threshold=low_stock_threshold,
            )

            session.add(variant)

            session.flush()

            # Record opening stock atomically.

            if opening_stock > 0:

                movement = InventoryMovement(
                    business_id=business_id,
                    variant_id=variant.id,
                    movement_type="OPENING_STOCK",
                    previous_stock=0,
                    change_quantity=opening_stock,
                    new_stock=opening_stock,
                    reason="Initial variant stock",
                )

                session.add(movement)

            session.flush()

            variant_id = variant.id
            product_name = product.name

        return {
            "success": True,
            "product_id": product_id,
            "variant_id": variant_id,
            "product_name": product_name,
            "message": "Product variant added successfully.",
        }

    except ProductServiceError:
        raise

    except IntegrityError as error:

        logger.warning(
            "Product variant creation rejected by database constraint."
        )

        error_message = str(error.orig).lower()

        if "sku" in error_message:
            raise ProductAlreadyExistsError(
                "This SKU already exists in your business."
            ) from error

        if (
            "color_size" in error_message
            or "variant" in error_message
        ):
            raise ProductAlreadyExistsError(
                "This product already has a variant "
                "with the same attribute combination."
            ) from error

        raise ProductServiceError(
            "The variant could not be saved because of a database constraint."
        ) from error

    except SQLAlchemyError as error:

        logger.exception(
            "Database error during variant creation."
        )

        raise ProductServiceError(
            "A database error occurred while adding the variant."
        ) from error

# ============================================================
# GET PRODUCT DETAILS FOR EDITING
# ============================================================

def get_product_details(business_id, product_id):

    _get_authorized_membership(business_id)

    product_id = _validate_positive_integer(
        product_id,
        "Product ID",
    )

    try:

        with business_session(business_id) as session:

            product = session.execute(
                select(Product).where(
                    Product.business_id == business_id,
                    Product.id == product_id,
                    Product.is_active.is_(True),
                )
            ).scalar_one_or_none()

            if product is None:
                raise ProductValidationError(
                    "Product not found or inactive."
                )

            return {
                "id": product.id,
                "name": product.name,
                "category": product.category,
                "brand": product.brand or "",
                "description": product.description or "",
            }

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Unable to retrieve product details."
        )

        raise ProductServiceError(
            "Could not load product details."
        ) from error


# ============================================================
# GET ACTIVE VARIANTS FOR EDITING
# ============================================================

def get_active_variants(business_id, product_id):

    _get_authorized_membership(business_id)

    product_id = _validate_positive_integer(
        product_id,
        "Product ID",
    )

    try:

        with business_session(business_id) as session:

            product_exists = session.execute(
                select(Product.id).where(
                    Product.business_id == business_id,
                    Product.id == product_id,
                    Product.is_active.is_(True),
                )
            ).scalar_one_or_none()

            if product_exists is None:
                raise ProductValidationError(
                    "Product not found or inactive."
                )

            variants = session.execute(
                select(ProductVariant).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.product_id == product_id,
                    ProductVariant.is_active.is_(True),
                ).order_by(ProductVariant.id)
            ).scalars().all()

            return [
                {
                    "id": variant.id,
                    "sku": variant.sku,
                    "size": variant.size or (variant.attributes or {}).get("size"),
                    "color": variant.color or (variant.attributes or {}).get("color"),
                    "attributes": dict(variant.attributes or {}),
                    "unit_of_measure": variant.unit_of_measure,
                    "purchase_price": float(
                        variant.purchase_price
                    ),
                    "selling_price": float(
                        variant.selling_price
                    ),
                    "quantity": variant.stock_quantity,
                    "low_stock_threshold": (
                        variant.low_stock_threshold
                    ),
                }
                for variant in variants
            ]

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Unable to retrieve product variants."
        )

        raise ProductServiceError(
            "Could not load product variants."
        ) from error


# ============================================================
# UPDATE PRODUCT
# ============================================================

def update_product(
    business_id,
    product_id,
    name,
    category,
    brand,
    description,
):

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES,
    )

    product_id = _validate_positive_integer(
        product_id,
        "Product ID",
    )

    name = _validate_text(
        name,
        "Product name",
        required=True,
        max_length=150,
    )

    category = _validate_text(
        category,
        "Category",
        required=True,
        max_length=100,
    )

    brand = _validate_text(
        brand,
        "Brand",
        max_length=100,
    )

    description = _validate_text(
        description,
        "Description",
    )

    try:

        with business_session(business_id) as session:

            product = session.execute(
                select(Product).where(
                    Product.business_id == business_id,
                    Product.id == product_id,
                    Product.is_active.is_(True),
                )
            ).scalar_one_or_none()

            if product is None:
                raise ProductValidationError(
                    "Product not found or inactive."
                )

            product.name = name
            product.category = category
            product.brand = brand
            product.description = description

            session.flush()

            product_name = product.name

        return {
            "success": True,
            "product_id": product_id,
            "product_name": product_name,
            "message": "Product updated successfully.",
        }

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Database error while updating product."
        )

        raise ProductServiceError(
            "Could not update the product."
        ) from error


# ============================================================
# UPDATE PRODUCT VARIANT
# ============================================================

def update_variant(
    business_id,
    variant_id,
    sku,
    size,
    color,
    purchase_price,
    selling_price,
    low_stock_threshold,
    attributes=None,
    unit_of_measure="piece",
):

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES,
    )

    variant_id = _validate_positive_integer(
        variant_id,
        "Variant ID",
    )

    sku = _validate_text(
        sku,
        "SKU",
        required=True,
        max_length=60,
    ).upper()

    size = _validate_text(
        size,
        "Size",
        required=False,
        max_length=30,
    )

    color = _validate_text(
        color,
        "Colour",
        required=False,
        max_length=50,
    )

    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    if size:
        existing_size = attributes.get("size")
        if existing_size and existing_size.casefold() != size.casefold():
            raise ProductValidationError(
                "Size is specified twice with different values. "
                "Use the Size / Option field or the additional attributes field, not both."
            )
        attributes["size"] = size
    if color:
        existing_color = attributes.get("color")
        if existing_color and existing_color.casefold() != color.casefold():
            raise ProductValidationError(
                "Colour / Model is specified twice with different values. "
                "Use the Colour / Model field or the additional attributes field, not both."
            )
        attributes["color"] = color
    try:
        attributes = parse_variant_attributes(attributes)
    except ValueError as error:
        raise ProductValidationError(str(error)) from error

    unit_of_measure = _validate_text(
        unit_of_measure,
        "Unit of measure",
        required=True,
        max_length=30,
    ).lower()

    purchase_price = _validate_decimal(
        purchase_price,
        "Purchase price",
    )

    selling_price = _validate_decimal(
        selling_price,
        "Selling price",
    )

    if selling_price < purchase_price:
        raise ProductValidationError(
            "Selling price is below purchase price."
        )

    low_stock_threshold = _validate_nonnegative_integer(
        low_stock_threshold,
        "Low stock threshold",
    )

    try:

        with business_session(business_id) as session:

            variant = session.execute(
                select(ProductVariant).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.id == variant_id,
                    ProductVariant.is_active.is_(True),
                )
            ).scalar_one_or_none()

            if variant is None:
                raise ProductValidationError(
                    "Variant not found or inactive."
                )

            # Check duplicate SKU, excluding the current variant.

            existing_sku = session.execute(
                select(ProductVariant.id).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.sku == sku,
                    ProductVariant.id != variant_id,
                )
            ).scalar_one_or_none()

            if existing_sku is not None:
                raise ProductAlreadyExistsError(
                    "This SKU already exists in your business."
                )

            # Check duplicate colour-size combination
            # within the same product.

            existing_combination = None
            if size and color:
                existing_combination = session.execute(
                    select(ProductVariant.id).where(
                        ProductVariant.business_id == business_id,
                        ProductVariant.product_id == variant.product_id,
                        ProductVariant.size == size,
                        ProductVariant.color == color,
                        ProductVariant.id != variant_id,
                    )
                ).scalar_one_or_none()

            if existing_combination is not None:
                raise ProductAlreadyExistsError(
                    "This product already has a variant "
                    "with the same size and colour."
                )

            existing_attributes = session.execute(
                select(ProductVariant.id).where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.product_id == variant.product_id,
                    ProductVariant.attributes == attributes,
                    ProductVariant.id != variant_id,
                )
            ).scalar_one_or_none()

            if existing_attributes is not None:
                raise ProductAlreadyExistsError(
                    "This product already has a variant with the same attributes."
                )

            # Update descriptive and pricing fields only.
            # Inventory quantity must be changed through
            # the inventory adjustment service.

            variant.sku = sku
            variant.size = size
            variant.color = color
            variant.attributes = attributes
            variant.unit_of_measure = unit_of_measure
            variant.purchase_price = purchase_price
            variant.selling_price = selling_price
            variant.low_stock_threshold = low_stock_threshold

            session.flush()

            updated_sku = variant.sku

        return {
            "success": True,
            "variant_id": variant_id,
            "sku": updated_sku,
            "message": "Variant updated successfully.",
        }

    except ProductServiceError:
        raise

    except IntegrityError as error:

        logger.warning(
            "Variant update rejected by database constraint."
        )

        error_message = str(error.orig).lower()

        if "sku" in error_message:
            raise ProductAlreadyExistsError(
                "This SKU already exists in your business."
            ) from error

        if (
            "color_size" in error_message
            or "variant" in error_message
        ):
            raise ProductAlreadyExistsError(
                "This product already has a variant "
                "with the same attribute combination."
            ) from error

        raise ProductServiceError(
            "The variant could not be updated."
        ) from error

    except SQLAlchemyError as error:

        logger.exception(
            "Database error while updating product variant."
        )

        raise ProductServiceError(
            "Could not update the product variant."
        ) from error

# ============================================================
# DEACTIVATE PRODUCT VARIANT
# ============================================================

def deactivate_variant(business_id, variant_id):

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES,
    )

    variant_id = _validate_positive_integer(
        variant_id,
        "Variant ID",
    )

    try:

        with business_session(business_id) as session:

            variant = session.execute(
                select(ProductVariant)
                .where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.id == variant_id,
                    ProductVariant.is_active.is_(True),
                )
                .with_for_update()
            ).scalar_one_or_none()

            if variant is None:
                raise ProductValidationError(
                    "Active product variant not found."
                )

            if variant.quantity != variant.stock_quantity:
                raise ProductServiceError(
                    "Stock columns do not match. "
                    "Inventory reconciliation is required."
                )

            if variant.stock_quantity != 0:
                raise ProductValidationError(
                    "Cannot deactivate a variant with existing stock. "
                    "Adjust or sell the remaining stock first."
                )

            variant.is_active = False

            session.flush()

        return {
            "success": True,
            "variant_id": variant_id,
            "message": "Product variant deactivated successfully.",
        }

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Database error while deactivating product variant."
        )

        raise ProductServiceError(
            "Could not deactivate the product variant."
        ) from error


# ============================================================
# DEACTIVATE PRODUCT
# ============================================================

def deactivate_product(business_id, product_id):

    _get_authorized_membership(
        business_id,
        ALLOWED_PRODUCT_ROLES,
    )

    product_id = _validate_positive_integer(
        product_id,
        "Product ID",
    )

    try:

        with business_session(business_id) as session:

            product = session.execute(
                select(Product)
                .where(
                    Product.business_id == business_id,
                    Product.id == product_id,
                    Product.is_active.is_(True),
                )
                .with_for_update()
            ).scalar_one_or_none()

            if product is None:
                raise ProductValidationError(
                    "Active product not found."
                )

            variants = session.execute(
                select(ProductVariant)
                .where(
                    ProductVariant.business_id == business_id,
                    ProductVariant.product_id == product_id,
                )
                .order_by(ProductVariant.id)
                .with_for_update()
            ).scalars().all()

            # Do not deactivate a product if any variant has
            # an outstanding or inconsistent stock balance.

            for variant in variants:

                if variant.quantity != variant.stock_quantity:
                    raise ProductServiceError(
                        f"Stock mismatch detected for variant "
                        f"{variant.id}. Inventory reconciliation "
                        "is required."
                    )

                if variant.stock_quantity != 0:
                    raise ProductValidationError(
                        f"Cannot deactivate this product. "
                        f"Variant {variant.id} still has "
                        f"{variant.stock_quantity} unit(s) in stock."
                    )

            # Soft-deactivate the product and all its variants.
            # Historical records and inventory movements remain.

            product.is_active = False

            for variant in variants:
                variant.is_active = False

            session.flush()

        return {
            "success": True,
            "product_id": product_id,
            "deactivated_variants": len(variants),
            "message": "Product and its variants deactivated successfully.",
        }

    except ProductServiceError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Database error while deactivating product."
        )

        raise ProductServiceError(
            "Could not deactivate the product."
        ) from error