import logging

from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4
import re

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session
from database.models import Sale, SaleItem, ProductVariant, Product

from services.financial_costing import extended_cost

from services.session_context import (
    require_business_membership,
    SessionContextError,
)


logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
ONE_HUNDRED = Decimal("100")

MAX_INTEGER = 2_147_483_647

MAX_UNIT_PRICE = Decimal("99999999.99")
MAX_TOTAL = Decimal("9999999999.99")

ALLOWED_ROLES = {"owner", "manager"}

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

    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a whole number.")

    if isinstance(value, int):
        result = value

    elif isinstance(value, str):
        value = value.strip()

        if not re.fullmatch(r"[0-9]+", value):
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

    if isinstance(value, bool):
        raise ValueError(f"Invalid {field_name}.")

    try:
        amount = Decimal(str(value))

    except (ValueError, TypeError, InvalidOperation):
        raise ValueError(f"Invalid {field_name}.")

    if not amount.is_finite() or amount < 0:
        raise ValueError(
            f"{field_name} must be a valid non-negative amount."
        )

    try:
        rounded = amount.quantize(CENT)

    except InvalidOperation:
        raise ValueError(f"Invalid {field_name}.")

    if amount != rounded:
        raise ValueError(
            f"{field_name} cannot contain more than two decimal places."
        )

    if rounded > maximum:
        raise ValueError(f"{field_name} exceeds the permitted limit.")

    return rounded


def _optional_text(value, field_name, max_length=None):

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be text.")

    value = value.strip() or None

    if (
        value is not None
        and max_length is not None
        and len(value) > max_length
    ):
        raise ValueError(
            f"{field_name} must not exceed {max_length} characters."
        )

    return value


# ============================================================
# DISCOUNT ALLOCATION
# ============================================================

def _allocate_discount(line_subtotals, discount):
    """
    Distribute a sale-level discount proportionally across
    individual sale items.

    Uses the largest-remainder method and integer paise.

    Args:
        line_subtotals:
            Dictionary mapping variant_id to its original
            line subtotal as Decimal.

        discount:
            Total sale discount as Decimal.

    Returns:
        Dictionary mapping variant_id to allocated
        discount_amount as Decimal.

    Guarantees:
        - Every allocation is non-negative.
        - No allocation exceeds its line subtotal.
        - All allocations have at most two decimal places.
        - Sum of allocations exactly equals the sale discount.
        - Ties are resolved deterministically by variant ID.
    """

    if not isinstance(line_subtotals, dict) or not line_subtotals:
        raise ValueError(
            "At least one sale item is required for discount allocation."
        )

    discount = _money(discount, "Discount")

    rows = []

    subtotal_cents = 0

    for variant_id, raw_subtotal in line_subtotals.items():

        line_subtotal = _money(
            raw_subtotal,
            f"Line subtotal for variant {variant_id}",
        )

        line_cents = int(line_subtotal * ONE_HUNDRED)

        subtotal_cents += line_cents

        rows.append(
            (variant_id, line_cents)
        )

    discount_cents = int(discount * ONE_HUNDRED)

    if discount_cents > subtotal_cents:
        raise ValueError(
            "Discount cannot exceed the sale subtotal."
        )

    if subtotal_cents == 0:

        if discount_cents != 0:
            raise ValueError(
                "A zero-subtotal sale cannot contain a discount."
            )

        return {
            variant_id: Decimal("0.00")
            for variant_id, _ in rows
        }

    # --------------------------------------------------------
    # CALCULATE PROPORTIONAL BASE ALLOCATIONS
    # --------------------------------------------------------

    allocated = {}
    remainders = []

    for variant_id, line_cents in rows:

        numerator = discount_cents * line_cents

        base_allocation, remainder = divmod(
            numerator,
            subtotal_cents,
        )

        allocated[variant_id] = base_allocation

        remainders.append(
            (variant_id, remainder)
        )

    # --------------------------------------------------------
    # DISTRIBUTE REMAINING PAISE
    # --------------------------------------------------------

    remaining_cents = (
        discount_cents - sum(allocated.values())
    )

    # Largest remainder first.
    # Variant ID provides deterministic tie-breaking.

    remainders.sort(
        key=lambda row: (-row[1], row[0])
    )

    if not 0 <= remaining_cents <= len(remainders):
        raise ValueError(
            "Discount allocation could not be reconciled."
        )

    for variant_id, remainder in remainders[:remaining_cents]:

        allocated[variant_id] += 1

    # --------------------------------------------------------
    # CONVERT BACK TO DECIMAL CURRENCY
    # --------------------------------------------------------

    result = {}

    for variant_id, line_cents in rows:

        discount_cents_for_item = allocated[variant_id]

        if discount_cents_for_item > line_cents:
            raise ValueError(
                f"Discount exceeds subtotal for variant {variant_id}."
            )

        result[variant_id] = (
            Decimal(discount_cents_for_item) / ONE_HUNDRED
        ).quantize(CENT)

    # --------------------------------------------------------
    # FINAL RECONCILIATION
    # --------------------------------------------------------

    allocated_total = sum(
        result.values(),
        Decimal("0.00"),
    ).quantize(CENT)

    if allocated_total != discount:
        raise ValueError(
            "Allocated item discounts do not equal the sale discount."
        )

    return result


# ============================================================
# AUTHORIZATION
# ============================================================

def _authorize_business(business_id):

    try:
        membership = require_business_membership(business_id)

    except SessionContextError as exc:
        raise ValueError(str(exc)) from exc

    if membership.business.id != business_id:
        raise ValueError(
            "You do not have access to this business."
        )

    if membership.role not in ALLOWED_ROLES:
        raise ValueError(
            "Only business owners and managers can create sales."
        )

    return membership


# ============================================================
# INVENTORY VALIDATION
# ============================================================

def _validate_stock(variant, sku):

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
            "The sale has been stopped to protect inventory."
        )

    return stock_quantity


# ============================================================
# CREATE SALE
# ============================================================

def create_sale(
    business_id,
    items: list[dict],
    customer_name: str | None = None,
    customer_phone: str | None = None,
    discount: Decimal | float | str = Decimal("0.00"),
    payment_method: str = "Cash",
    notes: str | None = None,
) -> dict:

    # --------------------------------------------------------
    # BUSINESS ID
    # --------------------------------------------------------

    try:
        business_id = UUID(str(business_id))

    except (ValueError, TypeError, AttributeError):
        return {
            "success": False,
            "message": "A valid business context is required.",
        }

    try:

        # ----------------------------------------------------
        # AUTHORIZATION
        # ----------------------------------------------------

        _authorize_business(business_id)

        # ----------------------------------------------------
        # VALIDATE INPUT
        # ----------------------------------------------------

        if not isinstance(items, (list, tuple)) or not items:
            raise ValueError("Add at least one product.")

        if len(items) > 500:
            raise ValueError(
                "A sale cannot contain more than 500 line items."
            )

        discount = _money(discount, "Discount")

        payment_method = _optional_text(
            payment_method,
            "Payment method",
            30,
        )

        if payment_method not in ALLOWED_PAYMENT_METHODS:
            raise ValueError("Select a valid payment method.")

        customer_name = _optional_text(
            customer_name,
            "Customer name",
            150,
        )

        customer_phone = _optional_text(
            customer_phone,
            "Customer phone",
            20,
        )

        notes = _optional_text(notes, "Notes")

        # ----------------------------------------------------
        # PREPARE ITEMS
        # ----------------------------------------------------

        prepared_items = []
        seen_variants = set()

        for item in items:

            if not isinstance(item, dict):
                raise ValueError("Invalid sale item.")

            variant_id = _strict_positive_int(
                item.get("variant_id"),
                "Product ID",
            )

            quantity = _strict_positive_int(
                item.get("quantity"),
                "Quantity",
            )

            if variant_id in seen_variants:
                raise ValueError(
                    "A product variant appears more than once. "
                    "Combine its quantities."
                )

            seen_variants.add(variant_id)

            prepared_items.append({
                "variant_id": variant_id,
                "quantity": quantity,
            })

        # ----------------------------------------------------
        # DATABASE TRANSACTION
        # ----------------------------------------------------

        with business_session(business_id) as session:

            variants = {}

            # Lock variants in ascending ID order to reduce
            # deadlock risk during concurrent transactions.

            for item in sorted(
                prepared_items,
                key=lambda x: x["variant_id"],
            ):

                row = session.execute(
                    select(ProductVariant, Product)
                    .join(
                        Product,
                        (Product.id == ProductVariant.product_id)
                        & (
                            Product.business_id
                            == ProductVariant.business_id
                        ),
                    )
                    .where(
                        ProductVariant.id == item["variant_id"],
                        ProductVariant.business_id == business_id,
                        Product.business_id == business_id,
                        ProductVariant.is_active.is_(True),
                        Product.is_active.is_(True),
                    )
                    .with_for_update(of=ProductVariant)
                ).one_or_none()

                if row is None:
                    raise ValueError(
                        f"Product variant {item['variant_id']} "
                        "does not exist, is inactive, "
                        "or does not belong to your business."
                    )

                variant, product = row

                available_stock = _validate_stock(
                    variant,
                    variant.sku,
                )

                if available_stock < item["quantity"]:
                    raise ValueError(
                        f"Insufficient stock for {product.name} "
                        f"(SKU: {variant.sku}). "
                        f"Available: {available_stock}, "
                        f"requested: {item['quantity']}."
                    )

                selling_price = _money(
                    variant.selling_price,
                    f"Selling price for SKU {variant.sku}",
                    MAX_UNIT_PRICE,
                )

                line_subtotal = selling_price * item["quantity"]

                if line_subtotal > MAX_TOTAL:
                    raise ValueError(
                        f"Line total exceeds the permitted limit "
                        f"for SKU {variant.sku}."
                    )

                if (
                    variant.average_cost is not None
                    and variant.average_cost_status in {"tracked", "estimated"}
                ):
                    unit_cost_snapshot = variant.average_cost
                    costing_status = variant.average_cost_status
                else:
                    unit_cost_snapshot = None
                    costing_status = "unknown"
                cogs_amount = extended_cost(
                    unit_cost_snapshot,
                    item["quantity"],
                )

                variants[item["variant_id"]] = {
                    "variant": variant,
                    "product": product,
                    "available_stock": available_stock,
                    "selling_price": selling_price,
                    "quantity": item["quantity"],
                    "subtotal": line_subtotal,
                    "unit_cost_snapshot": unit_cost_snapshot,
                    "cogs_amount": cogs_amount,
                    "costing_status": costing_status,
                }

            # ------------------------------------------------
            # CALCULATE SALE SUBTOTAL
            # ------------------------------------------------

            subtotal = sum(
                (
                    data["subtotal"]
                    for data in variants.values()
                ),
                Decimal("0.00"),
            ).quantize(CENT)

            if subtotal > MAX_TOTAL:
                raise ValueError(
                    "Sale subtotal exceeds the permitted limit."
                )

            if discount > subtotal:
                raise ValueError(
                    "Discount cannot exceed the sale subtotal."
                )

            # ------------------------------------------------
            # ALLOCATE DISCOUNT TO INDIVIDUAL SALE ITEMS
            # ------------------------------------------------

            line_subtotals = {
                variant_id: data["subtotal"]
                for variant_id, data in variants.items()
            }

            discount_allocations = _allocate_discount(
                line_subtotals=line_subtotals,
                discount=discount,
            )

            total_allocated_discount = sum(
                discount_allocations.values(),
                Decimal("0.00"),
            ).quantize(CENT)

            if total_allocated_discount != discount:
                raise ValueError(
                    "Sale discount allocation failed reconciliation."
                )

            # ------------------------------------------------
            # CALCULATE FINAL TOTAL
            # ------------------------------------------------

            total_amount = (
                subtotal - discount
            ).quantize(CENT)

            # ------------------------------------------------
            # CREATE SALE WITH UNIQUE TEMPORARY INVOICE
            # ------------------------------------------------

            sale = Sale(
                business_id=business_id,
                invoice_number=f"TEMP-{uuid4().hex}",
                customer_name=customer_name,
                customer_phone=customer_phone,
                subtotal=subtotal,
                discount=discount,
                total_amount=total_amount,
                payment_method=payment_method,
                notes=notes,
            )

            session.add(sale)
            session.flush()

            # The final invoice number is derived from the
            # generated database ID.

            sale.invoice_number = f"INV-{sale.id:08d}"

            # ------------------------------------------------
            # CREATE SALE ITEMS AND UPDATE INVENTORY
            # ------------------------------------------------

            for variant_id, data in variants.items():

                variant = data["variant"]
                quantity = data["quantity"]
                previous_stock = data["available_stock"]

                new_stock = previous_stock - quantity

                # Synchronize both stock columns.

                variant.quantity = new_stock
                variant.stock_quantity = new_stock

                line_subtotal = (
                    data["selling_price"] * quantity
                ).quantize(CENT)

                item_discount = discount_allocations[variant_id]

                # Store both the original line subtotal and
                # its allocated share of the sale discount.

                session.add(
                    SaleItem(
                        business_id=business_id,
                        sale_id=sale.id,
                        variant_id=variant_id,
                        quantity=quantity,
                        selling_price=data["selling_price"],
                        subtotal=line_subtotal,
                        discount_amount=item_discount,
                        unit_cost_snapshot=data["unit_cost_snapshot"],
                        cogs_amount=data["cogs_amount"],
                        costing_status=data["costing_status"],
                    )
                )

                # Record inventory movement.

                session.execute(
                    text("""
                        INSERT INTO public.inventory_movements (
                            business_id,
                            variant_id,
                            movement_type,
                            previous_stock,
                            change_quantity,
                            new_stock,
                            reason
                        )
                        VALUES (
                            :business_id,
                            :variant_id,
                            'SALE',
                            :previous_stock,
                            :change_quantity,
                            :new_stock,
                            :reason
                        )
                    """),
                    {
                        "business_id": business_id,
                        "variant_id": variant_id,
                        "previous_stock": previous_stock,
                        "change_quantity": -quantity,
                        "new_stock": new_stock,
                        "reason": f"Sale {sale.invoice_number}",
                    },
                )

            session.flush()

            # ------------------------------------------------
            # RETURN RESULT
            # ------------------------------------------------

            result = {
                "success": True,
                "message": (
                    "Sale completed and inventory updated successfully."
                ),
                "sale_id": sale.id,
                "invoice_number": sale.invoice_number,
                "subtotal": str(subtotal),
                "discount": str(discount),
                "total_amount": str(total_amount),
                "payment_method": payment_method,
                "item_discounts": {
                    str(variant_id): str(amount)
                    for variant_id, amount in discount_allocations.items()
                },
            }

        # Transaction commits after successful context exit.

        return result

    except ValueError as exc:

        return {
            "success": False,
            "message": str(exc),
        }

    except SQLAlchemyError:

        logger.exception(
            "Database error while creating a sale."
        )

        return {
            "success": False,
            "message": (
                "The sale could not be saved. "
                "No sale or inventory changes were committed. "
                "Check the application logs."
            ),
        }