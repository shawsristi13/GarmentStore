from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select, func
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


def process_return(
    business_id,
    sale_id,
    items,
    reason=None,
    notes=None,
    restock=True,
):
    """
    Process a return against an original sale belonging
    to the authenticated business.

    All database changes happen in one tenant-aware transaction.
    """

    # ------------------------------------------
    # VALIDATE BUSINESS CONTEXT
    # ------------------------------------------

    try:
        business_id = UUID(str(business_id))

    except (ValueError, TypeError, AttributeError):
        return {
            "success": False,
            "error": "A valid business context is required.",
        }

    if not items:
        return {
            "success": False,
            "error": "Add at least one return item.",
        }

    try:
        sale_id = int(sale_id)

        if sale_id <= 0:
            raise ValueError

    except (TypeError, ValueError):
        return {
            "success": False,
            "error": "Invalid original sale.",
        }

    if not isinstance(restock, bool):
        return {
            "success": False,
            "error": "Invalid inventory restock selection.",
        }

    reason = (reason or "").strip() or None
    notes = (notes or "").strip() or None

    if reason and len(reason) > 150:
        return {
            "success": False,
            "error": "Return reason is too long.",
        }

    # ------------------------------------------
    # DATABASE TRANSACTION
    # ------------------------------------------

    try:

        with business_session(business_id) as session:

            # ------------------------------------------
            # VALIDATE AND LOCK ORIGINAL SALE
            # ------------------------------------------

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

            # ------------------------------------------
            # VALIDATE REQUESTED ITEMS
            # ------------------------------------------

            requested = {}

            for item in items:

                try:
                    sale_item_id = int(item["sale_item_id"])
                    quantity = int(item["quantity"])

                    refund_amount = Decimal(
                        str(item.get("refund_amount", "0"))
                    )

                except (
                    KeyError,
                    TypeError,
                    ValueError,
                    InvalidOperation,
                ):
                    raise ValueError(
                        "Invalid return item information."
                    )

                if sale_item_id <= 0 or quantity <= 0:
                    raise ValueError(
                        "Return quantities and item IDs must be positive."
                    )

                if not refund_amount.is_finite() or refund_amount < 0:
                    raise ValueError(
                        "Refund amounts must be valid and non-negative."
                    )

                try:
                    refund_amount = refund_amount.quantize(
                        Decimal("0.01")
                    )

                except InvalidOperation:
                    raise ValueError("Invalid refund amount.")

                if sale_item_id in requested:
                    raise ValueError(
                        "The same sale item cannot appear more than once."
                    )

                requested[sale_item_id] = {
                    "quantity": quantity,
                    "refund_amount": refund_amount,
                }

            # ------------------------------------------
            # LOCK ORIGINAL SALE ITEMS
            # ------------------------------------------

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

            return_items = []
            total_refund = Decimal("0.00")

            # ------------------------------------------
            # VALIDATE RETURN QUANTITIES
            # ------------------------------------------

            for sale_item_id, request in requested.items():

                original_item = sale_items_by_id[sale_item_id]

                quantity = request["quantity"]
                refund_amount = request["refund_amount"]

                # Get previous returns belonging to this business.
                returned_quantity = session.execute(
                    select(
                        func.coalesce(
                            func.sum(SalesReturnItem.quantity),
                            0,
                        )
                    )
                    .join(
                        SalesReturn,
                        SalesReturn.id == SalesReturnItem.return_id,
                    )
                    .where(
                        SalesReturn.sale_id == sale_id,
                        SalesReturn.business_id == business_id,
                        SalesReturnItem.sale_item_id == sale_item_id,
                        SalesReturnItem.business_id == business_id,
                    )
                ).scalar_one()

                returned_quantity = int(returned_quantity or 0)

                remaining_quantity = (
                    int(original_item.quantity) - returned_quantity
                )

                if remaining_quantity < 0:
                    raise ValueError(
                        "Existing return records exceed the original "
                        "sold quantity. Manual investigation is required."
                    )

                if quantity > remaining_quantity:
                    raise ValueError(
                        f"Only {remaining_quantity} unit(s) remain "
                        f"eligible for return for sale item "
                        f"{sale_item_id}."
                    )

                # Validate refund against original unit price.
                original_value = (
                    Decimal(str(original_item.selling_price))
                    * quantity
                ).quantize(Decimal("0.01"))

                if refund_amount > original_value:
                    raise ValueError(
                        "The refund cannot exceed the original value "
                        "of the returned units."
                    )

                # --------------------------------------
                # VALIDATE PRODUCT VARIANT OWNERSHIP
                # --------------------------------------

                variant = session.execute(
                    select(ProductVariant)
                    .where(
                        ProductVariant.id == original_item.variant_id,
                        ProductVariant.business_id == business_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if variant is None:
                    raise ValueError(
                        "The product variant does not belong "
                        "to your business."
                    )

                if restock and not variant.is_active:
                    raise ValueError(
                        "The returned product variant is inactive. "
                        "Activate it before restocking."
                    )

                return_items.append(
                    {
                        "sale_item": original_item,
                        "variant": variant,
                        "quantity": quantity,
                        "refund_amount": refund_amount,
                    }
                )

                total_refund += refund_amount

            total_refund = total_refund.quantize(
                Decimal("0.01")
            )

            # ------------------------------------------
            # CREATE RETURN RECORD
            # ------------------------------------------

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

            # ------------------------------------------
            # CREATE RETURN ITEMS
            # ------------------------------------------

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
                    )
                )

                # --------------------------------------
                # RESTOCK INVENTORY IF REQUESTED
                # --------------------------------------

                if restock:

                    previous_stock = (
                        variant.stock_quantity
                        if variant.stock_quantity is not None
                        else variant.quantity
                    )

                    previous_stock = int(previous_stock or 0)

                    new_stock = previous_stock + quantity

                    variant.quantity = new_stock
                    variant.stock_quantity = new_stock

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
                "return_id": return_record.id,
                "return_number": return_record.return_number,
                "sale_id": sale_id,
                "refund_amount": str(total_refund),
                "restocked": restock,
            }

        # Transaction commits automatically on successful exit.
        return result

    except ValueError as exc:

        return {
            "success": False,
            "error": str(exc),
        }

    except (InvalidOperation, KeyError, TypeError) as exc:

        return {
            "success": False,
            "error": f"Invalid return information: {exc}",
        }

    except SQLAlchemyError:

        return {
            "success": False,
            "error": (
                "Database error while processing the return. "
                "No return or inventory changes were committed. "
                "Check the application logs."
            ),
        }