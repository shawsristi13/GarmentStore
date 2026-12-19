from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session
from database.models import (
    Purchase,
    PurchaseItem,
    ProductVariant,
    Supplier,
)


def create_purchase(
    business_id,
    supplier_id: int,
    items: list[dict],
    invoice_number: str | None = None,
    notes: str | None = None,
) -> dict:
    """
    Create a purchase for an authenticated business.

    Operations performed in one transaction:
    1. Validate the supplier belongs to the business.
    2. Validate product variants belong to the business.
    3. Lock product variants.
    4. Create purchase record.
    5. Create purchase items.
    6. Update inventory.
    7. Record inventory movements.

    Any failure rolls back the entire transaction.
    """

    try:
        business_id = UUID(str(business_id))
    except (ValueError, TypeError, AttributeError):
        return {
            "success": False,
            "message": "A valid business context is required.",
        }

    if not items:
        return {
            "success": False,
            "message": "Add at least one product.",
        }

    try:
        supplier_id = int(supplier_id)
    except (TypeError, ValueError):
        return {
            "success": False,
            "message": "Invalid supplier.",
        }

    if supplier_id <= 0:
        return {
            "success": False,
            "message": "Invalid supplier.",
        }

    prepared_items = []
    seen_variants = set()

    for item in items:

        try:
            variant_id = int(item["variant_id"])
            quantity = int(item["quantity"])
            price = Decimal(str(item["purchase_price"]))

        except (KeyError, TypeError, ValueError, InvalidOperation):
            return {
                "success": False,
                "message": (
                    "Each item needs a valid product, quantity, and price."
                ),
            }

        if variant_id <= 0 or quantity <= 0:
            return {
                "success": False,
                "message": (
                    "Product IDs and quantities must be positive."
                ),
            }

        if variant_id in seen_variants:
            return {
                "success": False,
                "message": (
                    "A product variant appears more than once. "
                    "Combine its quantities."
                ),
            }

        if not price.is_finite() or price < 0:
            return {
                "success": False,
                "message": (
                    "Purchase prices must be valid, non-negative numbers."
                ),
            }

        try:
            price = price.quantize(Decimal("0.01"))

        except InvalidOperation:
            return {
                "success": False,
                "message": "Invalid purchase price.",
            }

        prepared_items.append(
            {
                "variant_id": variant_id,
                "quantity": quantity,
                "purchase_price": price,
                "subtotal": (
                    price * quantity
                ).quantize(Decimal("0.01")),
            }
        )

        seen_variants.add(variant_id)

    try:

        with business_session(business_id) as session:

            # ------------------------------------------
            # VALIDATE SUPPLIER OWNERSHIP
            # ------------------------------------------

            supplier = session.execute(
                select(Supplier)
                .where(
                    Supplier.id == supplier_id,
                    Supplier.business_id == business_id,
                    Supplier.is_active.is_(True),
                )
            ).scalar_one_or_none()

            if supplier is None:
                raise ValueError(
                    "Supplier does not exist, is inactive, "
                    "or does not belong to your business."
                )

            # ------------------------------------------
            # LOCK AND VALIDATE PRODUCT VARIANTS
            # ------------------------------------------

            variants = {}

            for item in sorted(
                prepared_items,
                key=lambda x: x["variant_id"],
            ):

                variant = session.execute(
                    select(ProductVariant)
                    .where(
                        ProductVariant.id == item["variant_id"],
                        ProductVariant.business_id == business_id,
                        ProductVariant.is_active.is_(True),
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if variant is None:
                    raise ValueError(
                        f"Product variant {item['variant_id']} "
                        "does not exist, is inactive, "
                        "or does not belong to your business."
                    )

                variants[item["variant_id"]] = variant

            # ------------------------------------------
            # CALCULATE TOTAL
            # ------------------------------------------

            total_amount = sum(
                (
                    item["subtotal"]
                    for item in prepared_items
                ),
                Decimal("0.00"),
            ).quantize(Decimal("0.01"))

            # ------------------------------------------
            # CREATE PURCHASE
            # ------------------------------------------

            purchase = Purchase(
                business_id=business_id,
                supplier_id=supplier_id,
                invoice_number=(
                    (invoice_number or "").strip() or None
                ),
                total_amount=total_amount,
                notes=(notes or "").strip() or None,
            )

            session.add(purchase)
            session.flush()

            # ------------------------------------------
            # CREATE ITEMS AND UPDATE INVENTORY
            # ------------------------------------------

            for item in prepared_items:

                variant = variants[item["variant_id"]]

                previous_stock = int(
                    variant.stock_quantity or 0
                )

                new_stock = previous_stock + item["quantity"]

                # Keep both stock columns synchronized.
                variant.quantity = new_stock
                variant.stock_quantity = new_stock

                # Create purchase item.
                session.add(
                    PurchaseItem(
                        business_id=business_id,
                        purchase_id=purchase.id,
                        variant_id=item["variant_id"],
                        quantity=item["quantity"],
                        purchase_price=item["purchase_price"],
                        subtotal=item["subtotal"],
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

            purchase_id = purchase.id

        # business_session commits automatically on successful exit.

        return {
            "success": True,
            "message": (
                "Purchase saved and inventory updated successfully."
            ),
            "purchase_id": purchase_id,
            "total_amount": str(total_amount),
        }

    except ValueError as exc:

        return {
            "success": False,
            "message": str(exc),
        }

    except SQLAlchemyError:

        return {
            "success": False,
            "message": (
                "The purchase could not be saved. "
                "No purchase or inventory changes were committed. "
                "Check the application logs for technical details."
            ),
        }