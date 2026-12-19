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
    Exchange,
    ExchangeItem,
    Product,
    ProductVariant,
    InventoryMovement,
)


ALLOWED_PAYMENT_METHODS = {
    "Cash",
    "UPI",
    "Card",
    "Bank Transfer",
    "Other",
}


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

    Returned garment stock is increased.
    Replacement garment stock is decreased.

    All database changes happen in one tenant-aware transaction.
    """

    # ------------------------------------------
    # VALIDATE INPUT
    # ------------------------------------------

    try:
        business_id = UUID(str(business_id))
        sale_id = int(sale_id)
        original_sale_item_id = int(original_sale_item_id)
        replacement_variant_id = int(replacement_variant_id)
        quantity = int(quantity)

    except (ValueError, TypeError, AttributeError, OverflowError):
        return {
            "success": False,
            "error": "Invalid exchange information.",
        }

    if sale_id <= 0 or original_sale_item_id <= 0:
        return {
            "success": False,
            "error": "Invalid original sale or sale item.",
        }

    if replacement_variant_id <= 0:
        return {
            "success": False,
            "error": "Invalid replacement product.",
        }

    if quantity <= 0:
        return {
            "success": False,
            "error": "Exchange quantity must be greater than zero.",
        }

    if payment_method not in ALLOWED_PAYMENT_METHODS:
        return {
            "success": False,
            "error": "Invalid payment method.",
        }

    if reason and len(reason) > 255:
        return {
            "success": False,
            "error": "Exchange reason is too long.",
        }

    if notes and len(notes) > 2000:
        return {
            "success": False,
            "error": "Exchange notes are too long.",
        }

    try:

        with business_session(business_id) as session:

            # ------------------------------------------
            # 1. LOCK AND RETRIEVE ORIGINAL SALE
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
                    "The original sale was not found."
                )

            # ------------------------------------------
            # 2. LOCK ORIGINAL SALE ITEM
            # ------------------------------------------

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
                    "The selected item does not belong to this sale."
                )

            # ------------------------------------------
            # 3. CALCULATE PREVIOUSLY RETURNED QUANTITY
            # ------------------------------------------

            returned_quantity = session.execute(
                select(
                    func.coalesce(
                        func.sum(SalesReturnItem.quantity),
                        0,
                    )
                )
                .join(
                    SalesReturn,
                    (
                        (SalesReturn.id == SalesReturnItem.return_id)
                        & (
                            SalesReturn.business_id
                            == SalesReturnItem.business_id
                        )
                    ),
                )
                .where(
                    SalesReturn.sale_id == sale_id,
                    SalesReturn.business_id == business_id,
                    SalesReturnItem.business_id == business_id,
                    SalesReturnItem.sale_item_id
                    == original_sale_item_id,
                )
            ).scalar_one()

            # ------------------------------------------
            # 4. CALCULATE PREVIOUSLY EXCHANGED QUANTITY
            # ------------------------------------------

            exchanged_quantity = session.execute(
                select(
                    func.coalesce(
                        func.sum(ExchangeItem.quantity),
                        0,
                    )
                )
                .join(
                    Exchange,
                    (
                        (Exchange.id == ExchangeItem.exchange_id)
                        & (
                            Exchange.business_id
                            == ExchangeItem.business_id
                        )
                    ),
                )
                .where(
                    Exchange.sale_id == sale_id,
                    Exchange.business_id == business_id,
                    ExchangeItem.business_id == business_id,
                    ExchangeItem.original_sale_item_id
                    == original_sale_item_id,
                )
            ).scalar_one()

            remaining_quantity = (
                int(original_item.quantity)
                - int(returned_quantity or 0)
                - int(exchanged_quantity or 0)
            )

            if remaining_quantity <= 0:
                raise ValueError(
                    "No units remain eligible for exchange."
                )

            if quantity > remaining_quantity:
                raise ValueError(
                    f"Only {remaining_quantity} unit(s) remain "
                    "eligible for exchange."
                )

            # ------------------------------------------
            # 5. LOCK REPLACEMENT VARIANT
            # ------------------------------------------

            replacement_row = session.execute(
                select(ProductVariant, Product)
                .join(
                    Product,
                    (
                        (Product.id == ProductVariant.product_id)
                        & (
                            Product.business_id
                            == ProductVariant.business_id
                        )
                    ),
                )
                .where(
                    ProductVariant.id == replacement_variant_id,
                    ProductVariant.business_id == business_id,
                    Product.business_id == business_id,
                )
                .with_for_update(of=ProductVariant)
            ).first()

            if replacement_row is None:
                raise ValueError(
                    "The replacement product was not found "
                    "in this business."
                )

            replacement_variant, replacement_product = replacement_row

            if (
                not replacement_variant.is_active
                or not replacement_product.is_active
            ):
                raise ValueError(
                    "The replacement product is inactive."
                )

            # ------------------------------------------
            # 6. CHECK REPLACEMENT STOCK
            # ------------------------------------------

            replacement_stock = (
                replacement_variant.stock_quantity
                if replacement_variant.stock_quantity is not None
                else replacement_variant.quantity
            )

            replacement_stock = int(replacement_stock or 0)

            if replacement_stock < quantity:
                raise ValueError(
                    "Insufficient stock for the replacement item. "
                    f"Available: {replacement_stock}; "
                    f"requested: {quantity}."
                )

            # ------------------------------------------
            # 7. LOCK ORIGINAL VARIANT
            # ------------------------------------------

            original_variant = session.execute(
                select(ProductVariant)
                .where(
                    ProductVariant.id == original_item.variant_id,
                    ProductVariant.business_id == business_id,
                )
                .with_for_update()
            ).scalar_one_or_none()

            if original_variant is None:
                raise ValueError(
                    "The original product variant could not be found."
                )

            if original_variant.id == replacement_variant.id:
                raise ValueError(
                    "Choose a different variant for the replacement."
                )

            original_stock = (
                original_variant.stock_quantity
                if original_variant.stock_quantity is not None
                else original_variant.quantity
            )

            original_stock = int(original_stock or 0)

            # ------------------------------------------
            # 8. CALCULATE PRICE DIFFERENCE
            # ------------------------------------------

            original_price = Decimal(
                str(original_item.selling_price or 0)
            )

            replacement_price = Decimal(
                str(replacement_variant.selling_price or 0)
            )

            if (
                not original_price.is_finite()
                or not replacement_price.is_finite()
                or original_price < 0
                or replacement_price < 0
            ):
                raise ValueError(
                    "Product prices must be valid and non-negative."
                )

            original_value = original_price * quantity
            replacement_value = replacement_price * quantity

            difference = replacement_value - original_value

            additional_payment = max(
                difference,
                Decimal("0.00"),
            )

            refund_amount = max(
                -difference,
                Decimal("0.00"),
            )

            # ------------------------------------------
            # 9. CREATE EXCHANGE RECORD
            # ------------------------------------------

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

            # ------------------------------------------
            # 10. CREATE EXCHANGE ITEM
            # ------------------------------------------

            session.add(
                ExchangeItem(
                    business_id=business_id,
                    exchange_id=exchange.id,
                    original_sale_item_id=original_sale_item_id,
                    replacement_variant_id=replacement_variant_id,
                    quantity=quantity,
                    original_unit_price=original_price,
                    replacement_unit_price=replacement_price,
                )
            )

            # ------------------------------------------
            # 11. UPDATE INVENTORY
            # ------------------------------------------

            original_new_stock = original_stock + quantity
            replacement_new_stock = replacement_stock - quantity

            original_variant.quantity = original_new_stock
            original_variant.stock_quantity = original_new_stock

            replacement_variant.quantity = replacement_new_stock
            replacement_variant.stock_quantity = replacement_new_stock

            # ------------------------------------------
            # 12. RECORD RETURNED STOCK MOVEMENT
            # ------------------------------------------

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

            # ------------------------------------------
            # 13. RECORD REPLACEMENT STOCK MOVEMENT
            # ------------------------------------------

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

            session.flush()

            result = {
                "success": True,
                "exchange_id": exchange.id,
                "exchange_number": exchange.exchange_number,
                "sale_id": sale_id,
                "quantity": quantity,
                "original_price": str(original_price),
                "replacement_price": str(replacement_price),
                "additional_payment": str(additional_payment),
                "refund_amount": str(refund_amount),
                "payment_method": payment_method,
            }

        # Transaction commits automatically on successful exit.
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
            "error": f"Invalid exchange information: {exc}",
        }

    except SQLAlchemyError:

        return {
            "success": False,
            "error": (
                "A database error occurred while processing "
                "the exchange. Check the application terminal."
            ),
        }