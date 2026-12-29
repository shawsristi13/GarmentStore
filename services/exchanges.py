import logging

from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session

from database.models import (
    Sale,
    SaleItem,
    Exchange,
    ExchangeItem,
    Product,
    ProductVariant,
    InventoryMovement,
)

from services.transaction_eligibility import (
    get_remaining_quantity,
)

from services.discount_pricing import (
    calculate_sale_item_slice,
)

from services.financial_costing import (
    extended_cost,
    weighted_average_after_restock,
)

from services.session_context import (
    require_business_membership,
    SessionContextError,
)


# ============================================================
# CONFIGURATION
# ============================================================

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")

MAX_INTEGER = 2_147_483_647

MAX_UNIT_PRICE = Decimal("99999999.99")

MAX_TOTAL = Decimal("9999999999.99")

ALLOWED_ROLES = {
    "owner",
    "manager",
}

ALLOWED_PAYMENT_METHODS = {
    "Cash",
    "UPI",
    "Card",
    "Bank Transfer",
    "Other",
}


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _strict_positive_int(value, field_name):
    """
    Accept positive integers and digit-only strings.

    Reject booleans, floats and invalid integer values.
    """

    if isinstance(value, bool):
        raise ValueError(
            f"{field_name} must be a whole number."
        )

    if isinstance(value, int):
        result = value

    elif isinstance(value, str):

        value = value.strip()

        if not value.isdigit():
            raise ValueError(
                f"{field_name} must be a whole number."
            )

        result = int(value)

    else:
        raise ValueError(
            f"{field_name} must be a whole number."
        )

    if result <= 0 or result > MAX_INTEGER:
        raise ValueError(
            f"{field_name} must be a positive valid integer."
        )

    return result


def _money(value, field_name, maximum=MAX_TOTAL):
    """
    Validate monetary values.

    Monetary values must:
    - Be finite.
    - Be non-negative.
    - Have no more than two decimal places.
    - Stay within the permitted database range.
    """

    if isinstance(value, bool):
        raise ValueError(
            f"Invalid {field_name}."
        )

    try:
        amount = Decimal(str(value))

    except (ValueError, TypeError, InvalidOperation):
        raise ValueError(
            f"Invalid {field_name}."
        )

    if not amount.is_finite() or amount < 0:
        raise ValueError(
            f"{field_name} must be a valid non-negative amount."
        )

    try:
        rounded = amount.quantize(CENT)

    except InvalidOperation:
        raise ValueError(
            f"Invalid {field_name}."
        )

    if amount != rounded:
        raise ValueError(
            f"{field_name} cannot contain more than "
            "two decimal places."
        )

    if rounded > maximum:
        raise ValueError(
            f"{field_name} exceeds the permitted limit."
        )

    return rounded


def _optional_text(value, field_name, max_length=None):
    """
    Validate optional text fields.
    """

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} must be text."
        )

    value = value.strip() or None

    if (
        value is not None
        and max_length is not None
        and len(value) > max_length
    ):
        raise ValueError(
            f"{field_name} must not exceed "
            f"{max_length} characters."
        )

    return value


def _authorize_business(business_id):
    """
    Verify active business membership and role.

    Only business owners and managers can process exchanges.
    """

    try:

        membership = require_business_membership(
            business_id
        )

    except SessionContextError as exc:

        raise ValueError(
            str(exc)
        ) from exc

    if membership.business.id != business_id:
        raise ValueError(
            "You do not have access to this business."
        )

    if membership.role not in ALLOWED_ROLES:
        raise ValueError(
            "Only business owners and managers "
            "can process exchanges."
        )

    return membership


def _validate_stock(variant, sku):
    """
    Validate both stock columns.

    quantity and stock_quantity must:
    - Be integers.
    - Be non-negative.
    - Have identical values.
    """

    quantity = variant.quantity

    stock_quantity = variant.stock_quantity

    if (
        type(quantity) is not int
        or type(stock_quantity) is not int
    ):
        raise ValueError(
            f"Invalid stock data for SKU {sku}. "
            "Contact your business administrator."
        )

    if quantity < 0 or stock_quantity < 0:
        raise ValueError(
            f"Negative stock detected for SKU {sku}."
        )

    if quantity != stock_quantity:
        raise ValueError(
            f"Stock inconsistency detected for SKU {sku}. "
            "The exchange has been stopped to protect inventory."
        )

    return stock_quantity


# ============================================================
# PROCESS EXCHANGE
# ============================================================

def process_exchange(
    business_id,
    sale_id,
    original_sale_item_id,
    replacement_variant_id,
    quantity=1,
    reason=None,
    notes=None,
    payment_method="Cash",
):
    """
    Process a garment exchange within one business.

    Original returned garment:
        Stock increases.

    Replacement garment:
        Stock decreases.

    Exchange eligibility:
        Sold quantity
        - Previous returns
        - Previous exchanges

    Financial calculation:
        Replacement value
        - Discounted original exchanged value

    All database changes happen inside one tenant-aware
    transaction.
    """

    # --------------------------------------------------------
    # 1. VALIDATE BUSINESS ID
    # --------------------------------------------------------

    try:

        business_id = UUID(
            str(business_id)
        )

    except (ValueError, TypeError, AttributeError):

        return {
            "success": False,
            "error": "A valid business context is required.",
        }

    try:

        # ----------------------------------------------------
        # 2. AUTHORIZE BUSINESS MEMBERSHIP
        # ----------------------------------------------------

        _authorize_business(
            business_id
        )

        # ----------------------------------------------------
        # 3. VALIDATE IDENTIFIERS AND QUANTITY
        # ----------------------------------------------------

        sale_id = _strict_positive_int(
            sale_id,
            "Sale ID",
        )

        original_sale_item_id = _strict_positive_int(
            original_sale_item_id,
            "Original sale item ID",
        )

        replacement_variant_id = _strict_positive_int(
            replacement_variant_id,
            "Replacement variant ID",
        )

        quantity = _strict_positive_int(
            quantity,
            "Exchange quantity",
        )

        # ----------------------------------------------------
        # 4. VALIDATE TEXT INPUTS
        # ----------------------------------------------------

        reason = _optional_text(
            reason,
            "Exchange reason",
            255,
        )

        notes = _optional_text(
            notes,
            "Exchange notes",
            2000,
        )

        # ----------------------------------------------------
        # 5. VALIDATE PAYMENT METHOD
        # ----------------------------------------------------

        payment_method = _optional_text(
            payment_method,
            "Payment method",
            30,
        )

        if payment_method not in ALLOWED_PAYMENT_METHODS:
            raise ValueError(
                "Select a valid payment method."
            )

        # ====================================================
        # 6. DATABASE TRANSACTION
        # ====================================================

        with business_session(business_id) as session:

            # ------------------------------------------------
            # LOCK ORIGINAL SALE
            # ------------------------------------------------

            sale = session.execute(
                select(Sale)
                .where(
                    Sale.id == sale_id,
                    Sale.business_id == business_id,
                )
                .with_for_update()
            ).scalar_one_or_none()

            if sale is None:
                raise ValueError(
                    "The original sale was not found "
                    "in your business."
                )

            # ------------------------------------------------
            # LOCK ORIGINAL SALE ITEM
            # ------------------------------------------------

            original_item = session.execute(
                select(SaleItem)
                .where(
                    SaleItem.id == original_sale_item_id,
                    SaleItem.sale_id == sale_id,
                    SaleItem.business_id == business_id,
                )
                .with_for_update()
            ).scalar_one_or_none()

            if original_item is None:
                raise ValueError(
                    "The selected item does not belong "
                    "to this sale."
                )

            sold_quantity = _strict_positive_int(
                original_item.quantity,
                "Original sold quantity",
            )

            # ------------------------------------------------
            # CALCULATE REMAINING ELIGIBLE QUANTITY
            # ------------------------------------------------

            remaining_quantity = get_remaining_quantity(
                session=session,
                business_id=business_id,
                sale_id=sale_id,
                sale_item_id=original_sale_item_id,
                sold_quantity=sold_quantity,
            )

            remaining_quantity = int(
                remaining_quantity
            )

            if (
                remaining_quantity < 0
                or remaining_quantity > sold_quantity
            ):
                raise ValueError(
                    "Invalid remaining exchange quantity. "
                    "Review the previous return and exchange records."
                )

            if remaining_quantity <= 0:
                raise ValueError(
                    "No units remain eligible for exchange."
                )

            if quantity > remaining_quantity:
                raise ValueError(
                    f"Only {remaining_quantity} unit(s) remain "
                    "eligible for exchange after accounting for "
                    "previous returns and exchanges."
                )

            # ------------------------------------------------
            # LOCK BOTH VARIANTS IN ASCENDING ID ORDER
            # ------------------------------------------------

            variant_ids = sorted({
                original_item.variant_id,
                replacement_variant_id,
            })

            locked_variants = session.execute(
                select(ProductVariant)
                .where(
                    ProductVariant.id.in_(variant_ids),
                    ProductVariant.business_id == business_id,
                )
                .order_by(
                    ProductVariant.id
                )
                .with_for_update()
            ).scalars().all()

            variants_by_id = {
                variant.id: variant
                for variant in locked_variants
            }

            if len(variants_by_id) != len(variant_ids):
                raise ValueError(
                    "The original or replacement product variant "
                    "could not be found in your business."
                )

            original_variant = variants_by_id[
                original_item.variant_id
            ]

            replacement_variant = variants_by_id[
                replacement_variant_id
            ]

            # ------------------------------------------------
            # PREVENT SAME-VARIANT EXCHANGE
            # ------------------------------------------------

            if original_variant.id == replacement_variant.id:
                raise ValueError(
                    "Choose a different variant "
                    "for the replacement."
                )

            # ------------------------------------------------
            # VALIDATE REPLACEMENT PRODUCT
            # ------------------------------------------------

            replacement_product = session.execute(
                select(Product)
                .where(
                    Product.id == replacement_variant.product_id,
                    Product.business_id == business_id,
                )
                .with_for_update()
            ).scalar_one_or_none()

            if replacement_product is None:
                raise ValueError(
                    "The replacement product was not found "
                    "in your business."
                )

            if (
                not replacement_variant.is_active
                or not replacement_product.is_active
            ):
                raise ValueError(
                    "The replacement product is inactive."
                )

            # ------------------------------------------------
            # VALIDATE INVENTORY STOCK
            # ------------------------------------------------

            original_stock = _validate_stock(
                original_variant,
                original_variant.sku,
            )

            replacement_stock = _validate_stock(
                replacement_variant,
                replacement_variant.sku,
            )

            if replacement_stock < quantity:
                raise ValueError(
                    "Insufficient stock for the replacement item. "
                    f"Available: {replacement_stock}; "
                    f"requested: {quantity}."
                )

            if original_stock > MAX_INTEGER - quantity:
                raise ValueError(
                    "The resulting original-item stock "
                    "would exceed the permitted inventory limit."
                )

            # =================================================
            # 7. CALCULATE ORIGINAL DISCOUNTED VALUE
            # =================================================

            original_price = _money(
                original_item.selling_price,
                "Original selling price",
                MAX_UNIT_PRICE,
            )

            original_subtotal = _money(
                original_item.subtotal,
                "Original sale-item subtotal",
                MAX_TOTAL,
            )

            original_discount = _money(
                original_item.discount_amount,
                "Original sale-item discount",
                MAX_TOTAL,
            )

            # Units already consumed through previous returns
            # and exchanges must be excluded from allocation.

            consumed_before = (
                sold_quantity - remaining_quantity
            )

            original_slice = calculate_sale_item_slice(
                sold_quantity=sold_quantity,

                selling_price=original_price,

                line_subtotal=original_subtotal,

                line_discount=original_discount,

                consumed_before=consumed_before,

                quantity=quantity,
            )

            # Total original value attributable to these units,
            # after allocating their share of the sale discount.

            original_value = _money(
                original_slice["net_amount"],
                "Discounted original exchange value",
                MAX_TOTAL,
            )

            # Discount specifically assigned to the exchanged units.

            original_discount_amount = _money(
                original_slice["discount_amount"],
                "Allocated exchange discount",
                MAX_TOTAL,
            )

            # ------------------------------------------------
            # 8. CALCULATE REPLACEMENT VALUE
            # ------------------------------------------------

            replacement_price = _money(
                replacement_variant.selling_price,
                "Replacement selling price",
                MAX_UNIT_PRICE,
            )

            replacement_value = _money(
                replacement_price * quantity,
                "Replacement item total",
                MAX_TOTAL,
            )

            # Capture immutable cost basis for both sides of the exchange.
            original_unit_cost_snapshot = original_item.unit_cost_snapshot
            original_costing_status = (
                original_item.costing_status
                if original_unit_cost_snapshot is not None
                else "unknown"
            )
            if (
                replacement_variant.average_cost is not None
                and replacement_variant.average_cost_status in {"tracked", "estimated"}
            ):
                replacement_unit_cost_snapshot = replacement_variant.average_cost
                replacement_costing_status = replacement_variant.average_cost_status
            else:
                replacement_unit_cost_snapshot = None
                replacement_costing_status = "unknown"
            original_cogs_reversal_amount = extended_cost(
                original_unit_cost_snapshot, quantity
            )
            replacement_cogs_amount = extended_cost(
                replacement_unit_cost_snapshot, quantity
            )

            # ------------------------------------------------
            # 9. CALCULATE PAYMENT DIFFERENCE
            # ------------------------------------------------

            difference = (
                replacement_value - original_value
            ).quantize(CENT)

            additional_payment = max(
                difference,
                Decimal("0.00"),
            )

            refund_amount = max(
                -difference,
                Decimal("0.00"),
            )

            additional_payment = _money(
                additional_payment,
                "Additional payment",
                MAX_TOTAL,
            )

            refund_amount = _money(
                refund_amount,
                "Refund amount",
                MAX_TOTAL,
            )

            # =================================================
            # 10. CREATE EXCHANGE RECORD
            # =================================================

            exchange = Exchange(
                business_id=business_id,

                exchange_number="PENDING",

                sale_id=sale_id,

                customer_name=sale.customer_name,

                additional_payment=additional_payment,

                refund_amount=refund_amount,

                payment_method=payment_method,

                reason=reason,

                notes=notes,
            )

            session.add(exchange)

            session.flush()

            exchange.exchange_number = (
                f"EXC-{exchange.id:08d}"
            )

            # =================================================
            # 11. CREATE EXCHANGE ITEM
            # =================================================

            session.add(
                ExchangeItem(
                    business_id=business_id,

                    exchange_id=exchange.id,

                    original_sale_item_id=original_sale_item_id,

                    replacement_variant_id=replacement_variant_id,

                    quantity=quantity,

                    original_unit_price=original_price,

                    replacement_unit_price=replacement_price,

                    original_discount_amount=original_discount_amount,
                    original_unit_cost_snapshot=original_unit_cost_snapshot,
                    replacement_unit_cost_snapshot=replacement_unit_cost_snapshot,
                    original_cogs_reversal_amount=original_cogs_reversal_amount,
                    replacement_cogs_amount=replacement_cogs_amount,
                    original_costing_status=original_costing_status,
                    replacement_costing_status=replacement_costing_status,
                )
            )

            # =================================================
            # 12. UPDATE INVENTORY
            # =================================================

            original_new_stock = (
                original_stock + quantity
            )

            replacement_new_stock = (
                replacement_stock - quantity
            )

            # Update both stock columns together.

            original_variant.quantity = original_new_stock

            original_variant.stock_quantity = original_new_stock

            original_variant.average_cost, original_variant.average_cost_status = (
                weighted_average_after_restock(
                    current_quantity=original_stock,
                    current_average_cost=original_variant.average_cost,
                    returned_quantity=quantity,
                    returned_unit_cost=original_unit_cost_snapshot,
                    current_status=original_variant.average_cost_status,
                    returned_status=original_costing_status,
                )
            )

            replacement_variant.quantity = replacement_new_stock

            replacement_variant.stock_quantity = replacement_new_stock

            # =================================================
            # 13. RECORD ORIGINAL ITEM STOCK MOVEMENT
            # =================================================

            session.add(
                InventoryMovement(
                    business_id=business_id,

                    variant_id=original_variant.id,

                    movement_type="EXCHANGE_IN",

                    previous_stock=original_stock,

                    change_quantity=quantity,

                    new_stock=original_new_stock,

                    reason=(
                        f"Exchange {exchange.exchange_number}: "
                        "returned item"
                    ),
                )
            )

            # =================================================
            # 14. RECORD REPLACEMENT STOCK MOVEMENT
            # =================================================

            session.add(
                InventoryMovement(
                    business_id=business_id,

                    variant_id=replacement_variant.id,

                    movement_type="EXCHANGE_OUT",

                    previous_stock=replacement_stock,

                    change_quantity=-quantity,

                    new_stock=replacement_new_stock,

                    reason=(
                        f"Exchange {exchange.exchange_number}: "
                        "replacement item"
                    ),
                )
            )

            # ------------------------------------------------
            # FLUSH BEFORE COMMIT
            # ------------------------------------------------

            session.flush()

            # ------------------------------------------------
            # BUILD RESULT
            # ------------------------------------------------

            result = {
                "success": True,

                "exchange_id": exchange.id,

                "exchange_number": exchange.exchange_number,

                "sale_id": sale_id,

                "quantity": quantity,

                "original_price": str(original_price),

                "original_gross_value": str(
                    original_slice["gross_amount"]
                ),

                "original_discount_amount": str(
                    original_discount_amount
                ),

                "original_net_value": str(
                    original_value
                ),

                "replacement_price": str(
                    replacement_price
                ),

                "replacement_value": str(
                    replacement_value
                ),

                "additional_payment": str(
                    additional_payment
                ),

                "refund_amount": str(
                    refund_amount
                ),

                "payment_method": payment_method,
            }

        # Transaction commits automatically after
        # successful exit from business_session.

        return result

    except ValueError as exc:

        return {
            "success": False,
            "error": str(exc),
        }

    except (
        InvalidOperation,
        TypeError,
        OverflowError,
        KeyError,
    ) as exc:

        return {
            "success": False,
            "error": (
                f"Invalid exchange information: {exc}"
            ),
        }

    except SQLAlchemyError:

        logger.exception(
            "Database error while processing an exchange."
        )

        return {
            "success": False,
            "error": (
                "A database error occurred while processing "
                "the exchange. No exchange or inventory changes "
                "were committed. Check the application logs."
            ),
        }