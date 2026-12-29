import logging

from decimal import Decimal, InvalidOperation
from uuid import UUID
import re

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session

from database.models import (
    Purchase,
    PurchaseItem,
    ProductVariant,
    Product,
    Supplier,
)

from services.financial_costing import weighted_average_after_purchase

from services.session_context import (
    require_business_membership,
    SessionContextError,
)


logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
MAX_INTEGER = 2_147_483_647

MAX_UNIT_PRICE = Decimal("99999999.99")
MAX_TOTAL = Decimal("9999999999.99")

ALLOWED_ROLES = {"owner", "manager"}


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
        raise ValueError(
            f"{field_name} exceeds the permitted limit."
        )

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
            "Only business owners and managers can create purchases."
        )

    return membership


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
            "The purchase has been stopped to protect inventory."
        )

    return stock_quantity


# ============================================================
# CREATE PURCHASE
# ============================================================

def create_purchase(
    business_id,
    supplier_id: int,
    items: list[dict],
    invoice_number: str | None = None,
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

        supplier_id = _strict_positive_int(
            supplier_id,
            "Supplier ID",
        )

        if not isinstance(items, (list, tuple)) or not items:
            raise ValueError("Add at least one product.")

        if len(items) > 500:
            raise ValueError(
                "A purchase cannot contain more than 500 line items."
            )

        invoice_number = _optional_text(
            invoice_number,
            "Invoice number",
            100,
        )

        notes = _optional_text(notes, "Notes")

        # ----------------------------------------------------
        # PREPARE PURCHASE ITEMS
        # ----------------------------------------------------

        prepared_items = []
        seen_variants = set()

        for item in items:

            if not isinstance(item, dict):
                raise ValueError("Invalid purchase item.")

            variant_id = _strict_positive_int(
                item.get("variant_id"),
                "Product ID",
            )

            quantity = _strict_positive_int(
                item.get("quantity"),
                "Quantity",
            )

            purchase_price = _money(
                item.get("purchase_price"),
                "Purchase price",
                MAX_UNIT_PRICE,
            )

            if variant_id in seen_variants:
                raise ValueError(
                    "A product variant appears more than once. "
                    "Combine its quantities."
                )

            seen_variants.add(variant_id)

            line_subtotal = (
                purchase_price * quantity
            ).quantize(CENT)

            if line_subtotal > MAX_TOTAL:
                raise ValueError(
                    f"Line total exceeds the permitted limit "
                    f"for variant {variant_id}."
                )

            prepared_items.append({
                "variant_id": variant_id,
                "quantity": quantity,
                "purchase_price": purchase_price,
                "subtotal": line_subtotal,
            })

        # ----------------------------------------------------
        # DATABASE TRANSACTION
        # ----------------------------------------------------

        with business_session(business_id) as session:

            # ------------------------------------------------
            # VALIDATE AND LOCK SUPPLIER
            # ------------------------------------------------

            supplier = session.execute(
                select(Supplier)
                .where(
                    Supplier.id == supplier_id,
                    Supplier.business_id == business_id,
                    Supplier.is_active.is_(True),
                )
                .with_for_update()
            ).scalar_one_or_none()

            if supplier is None:
                raise ValueError(
                    "Supplier does not exist, is inactive, "
                    "or does not belong to your business."
                )

            # ------------------------------------------------
            # LOCK AND VALIDATE VARIANTS
            # ------------------------------------------------

            variants = {}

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

                _validate_stock(variant, variant.sku)

                previous_stock = variant.stock_quantity
                new_stock = previous_stock + item["quantity"]

                if new_stock > MAX_INTEGER:
                    raise ValueError(
                        f"Stock limit exceeded for SKU {variant.sku}."
                    )

                variants[item["variant_id"]] = variant

            # ------------------------------------------------
            # CALCULATE PURCHASE TOTAL
            # ------------------------------------------------

            total_amount = sum(
                (
                    item["subtotal"]
                    for item in prepared_items
                ),
                Decimal("0.00"),
            ).quantize(CENT)

            if total_amount > MAX_TOTAL:
                raise ValueError(
                    "Purchase total exceeds the permitted limit."
                )

            # ------------------------------------------------
            # CREATE PURCHASE HEADER
            # ------------------------------------------------

            purchase = Purchase(
                business_id=business_id,
                supplier_id=supplier_id,
                invoice_number=invoice_number,
                total_amount=total_amount,
                notes=notes,
            )

            session.add(purchase)
            session.flush()

            # ------------------------------------------------
            # CREATE ITEMS AND UPDATE INVENTORY
            # ------------------------------------------------

            for item in prepared_items:

                variant = variants[item["variant_id"]]

                previous_stock = variant.stock_quantity

                new_stock = previous_stock + item["quantity"]

                average_cost_before = variant.average_cost
                costing_status_before = variant.average_cost_status
                average_cost_after, costing_status_after = (
                    weighted_average_after_purchase(
                        current_quantity=previous_stock,
                        current_average_cost=average_cost_before,
                        incoming_quantity=item["quantity"],
                        incoming_unit_cost=item["purchase_price"],
                        current_status=costing_status_before,
                    )
                )

                # Synchronize stock and moving weighted-average cost in the
                # same transaction as the purchase receipt.
                variant.quantity = new_stock
                variant.stock_quantity = new_stock
                variant.average_cost = average_cost_after
                variant.average_cost_status = costing_status_after

                session.add(
                    PurchaseItem(
                        business_id=business_id,
                        purchase_id=purchase.id,
                        variant_id=item["variant_id"],
                        quantity=item["quantity"],
                        purchase_price=item["purchase_price"],
                        subtotal=item["subtotal"],
                        average_cost_before=average_cost_before,
                        average_cost_after=average_cost_after,
                        costing_status_before=costing_status_before or "unknown",
                        costing_status_after=costing_status_after,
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
                            'PURCHASE',
                            :previous_stock,
                            :change_quantity,
                            :new_stock,
                            :reason
                        )
                    """),
                    {
                        "business_id": business_id,
                        "variant_id": item["variant_id"],
                        "previous_stock": previous_stock,
                        "change_quantity": item["quantity"],
                        "new_stock": new_stock,
                        "reason": f"Purchase #{purchase.id}",
                    },
                )

            session.flush()

            result = {
                "success": True,
                "message": (
                    "Purchase saved and inventory updated successfully."
                ),
                "purchase_id": purchase.id,
                "total_amount": str(total_amount),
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
            "Database error while creating a purchase."
        )

        return {
            "success": False,
            "message": (
                "The purchase could not be saved. "
                "No purchase or inventory changes were committed. "
                "Check the application logs."
            ),
        }