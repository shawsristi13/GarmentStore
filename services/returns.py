import logging

from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session

from database.models import (
    Sale,
    SaleItem,
    SalesReturn,
    SalesReturnItem,
    ProductVariant,
    InventoryMovement,
)

from services.financial_costing import (
    extended_cost,
    weighted_average_after_restock,
)

from services.transaction_eligibility import get_remaining_quantity

from services.discount_pricing import calculate_sale_item_slice

from services.session_context import (
    require_business_membership,
    SessionContextError,
)


logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
MAX_INTEGER = 2_147_483_647

ALLOWED_ROLES = {"owner", "manager"}


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _strict_positive_int(value, field_name):

    if isinstance(value, bool):
        raise ValueError(
            f"{field_name} must be a positive integer."
        )

    if isinstance(value, int):
        result = value

    elif isinstance(value, str) and value.strip().isdigit():
        result = int(value.strip())

    else:
        raise ValueError(
            f"{field_name} must be a positive integer."
        )

    if result <= 0 or result > MAX_INTEGER:
        raise ValueError(
            f"{field_name} must be a valid positive integer."
        )

    return result


def _money(value, field_name):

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
            f"{field_name} cannot contain more than "
            "two decimal places."
        )

    return rounded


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
            "Only business owners and managers can process returns."
        )

    return membership


def _validate_stock(variant):

    quantity = variant.quantity
    stock_quantity = variant.stock_quantity

    if (
        type(quantity) is not int
        or type(stock_quantity) is not int
    ):
        raise ValueError(
            f"Invalid stock data for SKU {variant.sku}."
        )

    if quantity < 0 or stock_quantity < 0:
        raise ValueError(
            f"Negative stock detected for SKU {variant.sku}."
        )

    if quantity != stock_quantity:
        raise ValueError(
            f"Stock inconsistency detected for SKU {variant.sku}. "
            "Return processing has been stopped."
        )

    return stock_quantity


# ============================================================
# PROCESS RETURN
# ============================================================

def process_return(
    business_id,
    sale_id,
    items,
    reason=None,
    notes=None,
    restock=True,
):
    """
    Process a return against an original sale.

    Refund limits are calculated using the allocated discount
    on the original SaleItem.

    Previously returned and exchanged quantities are excluded
    from the remaining eligible quantity.

    All database operations happen in one tenant-aware transaction.
    """

    # --------------------------------------------------------
    # 1. VALIDATE BUSINESS CONTEXT
    # --------------------------------------------------------

    try:
        business_id = UUID(str(business_id))

    except (ValueError, TypeError, AttributeError):
        return {
            "success": False,
            "error": "A valid business context is required.",
        }

    try:
        sale_id = _strict_positive_int(
            sale_id,
            "Sale ID",
        )

    except ValueError as exc:
        return {
            "success": False,
            "error": str(exc),
        }

    if not isinstance(items, (list, tuple)) or not items:
        return {
            "success": False,
            "error": "Add at least one return item.",
        }

    if len(items) > 500:
        return {
            "success": False,
            "error": "Too many return items.",
        }

    if not isinstance(restock, bool):
        return {
            "success": False,
            "error": "Invalid inventory restock selection.",
        }

    if reason is not None and not isinstance(reason, str):
        return {
            "success": False,
            "error": "Invalid return reason.",
        }

    if notes is not None and not isinstance(notes, str):
        return {
            "success": False,
            "error": "Invalid return notes.",
        }

    reason = (reason or "").strip() or None
    notes = (notes or "").strip() or None

    if reason and len(reason) > 150:
        return {
            "success": False,
            "error": "Return reason is too long.",
        }

    if notes and len(notes) > 2000:
        return {
            "success": False,
            "error": "Return notes are too long.",
        }

    # --------------------------------------------------------
    # 2. VALIDATE REQUESTED RETURN ITEMS
    # --------------------------------------------------------

    requested = {}

    try:

        for item in items:

            if not isinstance(item, dict):
                raise ValueError(
                    "Invalid return item information."
                )

            sale_item_id = _strict_positive_int(
                item.get("sale_item_id"),
                "Sale item ID",
            )

            quantity = _strict_positive_int(
                item.get("quantity"),
                "Return quantity",
            )

            refund_amount = _money(
                item.get("refund_amount", "0.00"),
                "Refund amount",
            )

            if sale_item_id in requested:
                raise ValueError(
                    "The same sale item cannot appear more than once."
                )

            requested[sale_item_id] = {
                "quantity": quantity,
                "refund_amount": refund_amount,
            }

        # ----------------------------------------------------
        # 3. AUTHORIZE BUSINESS
        # ----------------------------------------------------

        _authorize_business(business_id)

        # ----------------------------------------------------
        # 4. DATABASE TRANSACTION
        # ----------------------------------------------------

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
                    "The original sale was not found in your business."
                )

            # ------------------------------------------------
            # LOCK ORIGINAL SALE ITEMS
            # ------------------------------------------------

            sale_items = session.execute(
                select(SaleItem)
                .where(
                    SaleItem.id.in_(list(requested)),
                    SaleItem.sale_id == sale_id,
                    SaleItem.business_id == business_id,
                )
                .order_by(SaleItem.id)
                .with_for_update()
            ).scalars().all()

            sale_items_by_id = {
                item.id: item
                for item in sale_items
            }

            if len(sale_items_by_id) != len(requested):
                raise ValueError(
                    "One or more items do not belong to this sale "
                    "or business."
                )

            # ------------------------------------------------
            # LOCK PRODUCT VARIANTS IN ASCENDING ID ORDER
            # ------------------------------------------------

            variant_ids = sorted({
                item.variant_id
                for item in sale_items
            })

            variants = session.execute(
                select(ProductVariant)
                .where(
                    ProductVariant.id.in_(variant_ids),
                    ProductVariant.business_id == business_id,
                )
                .order_by(ProductVariant.id)
                .with_for_update()
            ).scalars().all()

            variants_by_id = {
                variant.id: variant
                for variant in variants
            }

            if len(variants_by_id) != len(variant_ids):
                raise ValueError(
                    "One or more product variants could not be found "
                    "in your business."
                )

            # ------------------------------------------------
            # VALIDATE QUANTITIES AND CALCULATE REFUNDS
            # ------------------------------------------------

            return_items = []
            total_refund = Decimal("0.00")
            refund_details = []

            for sale_item_id, request in requested.items():

                original_item = sale_items_by_id[sale_item_id]

                quantity = request["quantity"]
                refund_amount = request["refund_amount"]

                # ............................................
                # CHECK PREVIOUS RETURNS AND EXCHANGES
                # ............................................

                remaining_quantity = get_remaining_quantity(
                    session=session,
                    business_id=business_id,
                    sale_id=sale_id,
                    sale_item_id=sale_item_id,
                    sold_quantity=original_item.quantity,
                )

                if (
                    type(remaining_quantity) is not int
                    or remaining_quantity < 0
                    or remaining_quantity > original_item.quantity
                ):
                    raise ValueError(
                        f"Invalid transaction eligibility data "
                        f"for sale item {sale_item_id}."
                    )

                if quantity > remaining_quantity:
                    raise ValueError(
                        f"Only {remaining_quantity} unit(s) remain "
                        f"eligible for return for sale item "
                        f"{sale_item_id}, after accounting for "
                        "previous returns and exchanges."
                    )

                consumed_before = (
                    original_item.quantity - remaining_quantity
                )

                # ............................................
                # CALCULATE DISCOUNTED VALUE OF RETURNED UNITS
                # ............................................

                item_value = calculate_sale_item_slice(
                    sold_quantity=original_item.quantity,
                    selling_price=original_item.selling_price,
                    line_subtotal=original_item.subtotal,
                    line_discount=original_item.discount_amount,
                    consumed_before=consumed_before,
                    quantity=quantity,
                )

                maximum_refund = item_value["net_amount"]

                if refund_amount > maximum_refund:
                    raise ValueError(
                        f"Refund for sale item {sale_item_id} "
                        f"cannot exceed its discounted value "
                        f"of ₹{maximum_refund}."
                    )

                # ............................................
                # VALIDATE VARIANT AND RESTOCK ELIGIBILITY
                # ............................................

                variant = variants_by_id[
                    original_item.variant_id
                ]

                if restock and not variant.is_active:
                    raise ValueError(
                        "The returned product variant is inactive. "
                        "Activate it before restocking."
                    )

                previous_stock = _validate_stock(variant)

                new_stock = previous_stock + quantity

                if new_stock > MAX_INTEGER:
                    raise ValueError(
                        f"Stock limit exceeded for SKU {variant.sku}."
                    )

                unit_cost_snapshot = original_item.unit_cost_snapshot
                costing_status = (
                    original_item.costing_status
                    if unit_cost_snapshot is not None
                    else "unknown"
                )
                cogs_reversal_amount = (
                    extended_cost(unit_cost_snapshot, quantity)
                    if restock
                    else None
                )

                return_items.append({
                    "sale_item": original_item,
                    "variant": variant,
                    "quantity": quantity,
                    "refund_amount": refund_amount,
                    "maximum_refund": maximum_refund,
                    "discount_amount": item_value[
                        "discount_amount"
                    ],
                    "previous_stock": previous_stock,
                    "new_stock": new_stock,
                    "unit_cost_snapshot": unit_cost_snapshot,
                    "cogs_reversal_amount": cogs_reversal_amount,
                    "costing_status": costing_status,
                })

                total_refund += refund_amount

                refund_details.append({
                    "sale_item_id": sale_item_id,
                    "quantity": quantity,
                    "maximum_refund": str(maximum_refund),
                    "recorded_refund": str(refund_amount),
                })

            total_refund = total_refund.quantize(CENT)

            # ------------------------------------------------
            # CREATE RETURN RECORD
            # ------------------------------------------------

            return_record = SalesReturn(
                business_id=business_id,
                return_number="PENDING",
                sale_id=sale_id,
                customer_name=sale.customer_name,
                refund_amount=total_refund,
                reason=reason,
                notes=notes,
            )

            session.add(return_record)
            session.flush()

            return_record.return_number = (
                f"RET-{return_record.id:08d}"
            )

            # ------------------------------------------------
            # CREATE RETURN ITEMS AND UPDATE INVENTORY
            # ------------------------------------------------

            for entry in return_items:

                original_item = entry["sale_item"]
                variant = entry["variant"]
                quantity = entry["quantity"]
                refund_amount = entry["refund_amount"]

                session.add(
                    SalesReturnItem(
                        business_id=business_id,
                        return_id=return_record.id,
                        sale_item_id=original_item.id,
                        quantity=quantity,
                        refund_amount=refund_amount,
                        restock=restock,
                        unit_cost_snapshot=entry["unit_cost_snapshot"],
                        cogs_reversal_amount=entry["cogs_reversal_amount"],
                        costing_status=entry["costing_status"],
                    )
                )

                if restock:

                    previous_stock = entry["previous_stock"]
                    new_stock = entry["new_stock"]

                    variant.quantity = new_stock
                    variant.stock_quantity = new_stock

                    variant.average_cost, variant.average_cost_status = (
                        weighted_average_after_restock(
                            current_quantity=previous_stock,
                            current_average_cost=variant.average_cost,
                            returned_quantity=quantity,
                            returned_unit_cost=entry["unit_cost_snapshot"],
                            current_status=variant.average_cost_status,
                            returned_status=entry["costing_status"],
                        )
                    )

                    session.add(
                        InventoryMovement(
                            business_id=business_id,
                            variant_id=variant.id,
                            movement_type="RETURN",
                            previous_stock=previous_stock,
                            change_quantity=quantity,
                            new_stock=new_stock,
                            reason=(
                                f"Customer return "
                                f"{return_record.return_number}"
                            ),
                        )
                    )

            session.flush()

            result = {
                "success": True,
                "message": "Return processed successfully.",
                "return_id": return_record.id,
                "return_number": return_record.return_number,
                "sale_id": sale_id,
                "refund_amount": str(total_refund),
                "restocked": restock,
                "items": refund_details,
            }

        # The transaction commits after successful context exit.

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
    ) as exc:

        return {
            "success": False,
            "error": f"Invalid return information: {exc}",
        }

    except SQLAlchemyError:

        logger.exception(
            "Database error while processing a return."
        )

        return {
            "success": False,
            "error": (
                "Database error while processing the return. "
                "No return or inventory changes were committed. "
                "Check the application logs."
            ),
        }