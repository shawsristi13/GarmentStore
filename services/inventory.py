import logging

from uuid import UUID

from sqlalchemy import select, and_
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session
from database.models import (
    Product,
    ProductVariant,
    InventoryMovement,
)

from services.session_context import (
    require_business_membership,
    AuthenticationRequired,
    BusinessAccessDenied,
)


logger = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

MANAGE_INVENTORY_ROLES = {
    "owner",
    "manager",
}

ALLOWED_ADJUSTMENT_TYPES = {
    "ADD",
    "REMOVE",
    "SET",
}

MAX_STOCK_QUANTITY = 2_147_483_647


# ============================================================
# CUSTOM EXCEPTIONS
# ============================================================

class InventoryError(Exception):
    """Base exception for inventory operations."""


class InventoryAuthorizationError(InventoryError):
    """Raised when a user lacks inventory permissions."""


# ============================================================
# BUSINESS VALIDATION
# ============================================================

def _validate_business_id(business_id):

    if not isinstance(business_id, UUID):
        raise InventoryError(
            "A valid business context is required."
        )


# ============================================================
# MEMBERSHIP AND ROLE AUTHORIZATION
# ============================================================

def _require_membership(business_id, allowed_roles=None):
    """
    Verify that the authenticated user has an active
    membership in the requested business.

    Optional allowed_roles restricts stock modifications.
    """

    _validate_business_id(business_id)

    try:

        membership = require_business_membership(business_id)

    except (AuthenticationRequired, BusinessAccessDenied) as error:

        raise InventoryAuthorizationError(
            "You do not have access to this business."
        ) from error

    if membership.business.id != business_id:
        raise InventoryAuthorizationError(
            "Business access validation failed."
        )

    if (
        allowed_roles is not None
        and membership.role not in allowed_roles
    ):
        raise InventoryAuthorizationError(
            "You do not have permission to adjust inventory."
        )

    return membership


# ============================================================
# QUANTITY VALIDATION
# ============================================================

def _validate_quantity(amount, allow_zero=True):

    if isinstance(amount, bool) or not isinstance(amount, int):

        raise InventoryError(
            "Stock quantity must be a whole number."
        )

    if amount < 0:

        raise InventoryError(
            "Stock quantity cannot be negative."
        )

    if not allow_zero and amount == 0:

        raise InventoryError(
            "Stock adjustment must be greater than zero."
        )

    if amount > MAX_STOCK_QUANTITY:

        raise InventoryError(
            "Stock quantity exceeds the supported database limit."
        )

    return amount


# ============================================================
# INVENTORY RETRIEVAL
# ============================================================

def get_inventory(business_id):
    """
    Retrieve active inventory belonging to the authenticated
    user's selected business.
    """

    _require_membership(business_id)

    try:

        with business_session(business_id) as session:

            statement = (
                select(ProductVariant, Product)
                .join(
                    Product,
                    and_(
                        Product.id == ProductVariant.product_id,
                        Product.business_id == ProductVariant.business_id,
                    ),
                )
                .where(
                    ProductVariant.business_id == business_id,
                    Product.business_id == business_id,
                    ProductVariant.is_active.is_(True),
                    Product.is_active.is_(True),
                )
                .order_by(
                    Product.name.asc(),
                    ProductVariant.size.asc(),
                    ProductVariant.id.asc(),
                )
            )

            results = session.execute(statement).all()

            rows = []

            for variant, product in results:

                rows.append({
                    "variant_id": variant.id,
                    "product_id": product.id,
                    "product": product.name,
                    "category": product.category,
                    "sku": variant.sku,
                    "size": variant.size,
                    "color": variant.color,
                    "attributes": dict(variant.attributes or {}),
                    "unit_of_measure": variant.unit_of_measure,
                    "quantity": variant.quantity,
                    "stock_quantity": variant.stock_quantity,
                    "stock_consistent": (
                        variant.quantity == variant.stock_quantity
                    ),
                    "purchase_price": float(
                        variant.purchase_price
                    ),
                    "selling_price": float(
                        variant.selling_price
                    ),
                    "low_stock_threshold": (
                        variant.low_stock_threshold
                    ),
                })

            return rows

    except InventoryError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Database error while retrieving inventory."
        )

        raise InventoryError(
            "Unable to load inventory for this business."
        ) from error


# ============================================================
# INVENTORY MOVEMENT HISTORY
# ============================================================

def get_inventory_movements(
    business_id,
    limit=100,
    variant_id=None,
):
    """
    Retrieve recent inventory movements belonging to one business.

    Historical movements remain visible even when a product
    or variant is inactive.
    """

    _require_membership(business_id)

    limit = _validate_quantity(limit, allow_zero=False)

    if limit > 500:
        raise InventoryError(
            "Movement history limit cannot exceed 500 records."
        )

    if variant_id is not None:
        variant_id = _validate_quantity(
            variant_id,
            allow_zero=False,
        )

    try:

        with business_session(business_id) as session:

            statement = (
                select(
                    InventoryMovement,
                    ProductVariant,
                    Product,
                )
                .join(
                    ProductVariant,
                    and_(
                        ProductVariant.id == InventoryMovement.variant_id,
                        ProductVariant.business_id == InventoryMovement.business_id,
                    ),
                )
                .join(
                    Product,
                    and_(
                        Product.id == ProductVariant.product_id,
                        Product.business_id == ProductVariant.business_id,
                    ),
                )
                .where(
                    InventoryMovement.business_id == business_id,
                    ProductVariant.business_id == business_id,
                    Product.business_id == business_id,
                )
                .order_by(
                    InventoryMovement.created_at.desc(),
                    InventoryMovement.id.desc(),
                )
                .limit(limit)
            )

            if variant_id is not None:

                statement = statement.where(
                    InventoryMovement.variant_id == variant_id
                )

            results = session.execute(statement).all()

            return [
                {
                    "movement_id": movement.id,
                    "created_at": movement.created_at,
                    "product": product.name,
                    "sku": variant.sku,
                    "movement_type": movement.movement_type,
                    "previous_stock": movement.previous_stock,
                    "change_quantity": movement.change_quantity,
                    "new_stock": movement.new_stock,
                    "reason": movement.reason,
                    "variant_id": variant.id,
                }
                for movement, variant, product in results
            ]

    except InventoryError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Unable to retrieve inventory movement history."
        )

        raise InventoryError(
            "Unable to load inventory movement history."
        ) from error


# ============================================================
# ADJUST STOCK
# ============================================================

def adjust_stock(
    business_id,
    variant_id,
    adjustment_type,
    amount,
    reason,
):
    """
    Adjust stock for an active variant belonging to the
    authenticated user's business.

    ADD:
        Increase existing stock.

    REMOVE:
        Decrease existing stock.

    SET:
        Set the exact stock quantity.

    Stock changes and inventory movement creation are
    committed atomically in one tenant-aware transaction.
    """

    # --------------------------------------------------------
    # 1. AUTHORIZATION
    # --------------------------------------------------------

    _require_membership(
        business_id,
        MANAGE_INVENTORY_ROLES,
    )

    # --------------------------------------------------------
    # 2. VALIDATE INPUT
    # --------------------------------------------------------

    if not isinstance(variant_id, int) or isinstance(variant_id, bool):
        raise InventoryError(
            "Invalid product variant."
        )

    if variant_id <= 0:
        raise InventoryError(
            "Invalid product variant."
        )

    if not isinstance(adjustment_type, str):

        raise InventoryError(
            "Invalid stock adjustment type."
        )

    adjustment_type = adjustment_type.upper().strip()

    if adjustment_type not in ALLOWED_ADJUSTMENT_TYPES:

        raise InventoryError(
            "Invalid stock adjustment type."
        )

    amount = _validate_quantity(
        amount,
        allow_zero=(adjustment_type == "SET"),
    )

    if not isinstance(reason, str) or not reason.strip():

        raise InventoryError(
            "Please provide a reason for the adjustment."
        )

    reason = reason.strip()

    if len(reason) > 255:

        raise InventoryError(
            "Reason must be 255 characters or fewer."
        )

    # --------------------------------------------------------
    # 3. DATABASE TRANSACTION
    # --------------------------------------------------------

    try:

        with business_session(business_id) as session:

            # Lock the selected variant.
            #
            # This prevents simultaneous stock adjustments
            # from calculating new stock using stale values.

            statement = (
                select(ProductVariant)
                .join(
                    Product,
                    and_(
                        Product.id == ProductVariant.product_id,
                        Product.business_id == ProductVariant.business_id,
                    ),
                )
                .where(
                    ProductVariant.id == variant_id,
                    ProductVariant.business_id == business_id,
                    ProductVariant.is_active.is_(True),
                    Product.is_active.is_(True),
                )
                .with_for_update(of=ProductVariant)
            )

            variant = session.scalars(statement).first()

            if variant is None:

                raise InventoryError(
                    "The selected variant was not found, "
                    "is inactive, or does not belong to this business."
                )

            # ------------------------------------------------
            # 4. CHECK STOCK COLUMN CONSISTENCY
            # ------------------------------------------------

            if variant.quantity != variant.stock_quantity:

                raise InventoryError(
                    "Inventory inconsistency detected. "
                    "The quantity and stock_quantity columns "
                    "do not match. Reconciliation is required "
                    "before adjusting this variant."
                )

            previous_stock = variant.stock_quantity

            # ------------------------------------------------
            # 5. CALCULATE NEW STOCK
            # ------------------------------------------------

            if adjustment_type == "ADD":

                new_stock = previous_stock + amount

            elif adjustment_type == "REMOVE":

                new_stock = previous_stock - amount

            else:

                new_stock = amount

            if new_stock < 0:

                raise InventoryError(
                    f"Insufficient stock. "
                    f"Current stock: {previous_stock}."
                )

            if new_stock > MAX_STOCK_QUANTITY:

                raise InventoryError(
                    "Resulting stock exceeds the supported database limit."
                )

            change_quantity = new_stock - previous_stock

            # ------------------------------------------------
            # 6. UPDATE INVENTORY
            # ------------------------------------------------

            if change_quantity != 0:

                variant.quantity = new_stock
                variant.stock_quantity = new_stock

                # Manual stock additions have no supplier-cost evidence.
                # Do not silently value those units at an unrelated cost.
                if new_stock > previous_stock:
                    variant.average_cost = None
                    variant.average_cost_status = "unknown"

                # Create movement record inside the same
                # database transaction.

                movement = InventoryMovement(
                    business_id=business_id,
                    variant_id=variant.id,
                    movement_type=adjustment_type,
                    previous_stock=previous_stock,
                    change_quantity=change_quantity,
                    new_stock=new_stock,
                    reason=reason,
                )

                session.add(movement)

                session.flush()

                movement_id = movement.id

            else:

                movement_id = None

            result = {
                "variant_id": variant.id,
                "sku": variant.sku,
                "movement_type": adjustment_type,
                "previous_stock": previous_stock,
                "change_quantity": change_quantity,
                "new_stock": new_stock,
                "reason": reason,
                "movement_id": movement_id,
                "movement_recorded": (
                    movement_id is not None
                ),
            }

        # business_session commits automatically here.

        return result

    except InventoryError:
        raise

    except SQLAlchemyError as error:

        logger.exception(
            "Database error during inventory adjustment."
        )

        raise InventoryError(
            "Inventory adjustment failed. "
            "No stock changes were committed."
        ) from error