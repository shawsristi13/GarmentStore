from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session
from database.models import ProductVariant


class InventoryError(Exception):
    """Raised when an inventory operation cannot be completed."""


def _validate_business_id(business_id):
    if not isinstance(business_id, UUID):
        raise InventoryError("A valid business context is required.")


def get_inventory(business_id):
    """Return active inventory belonging to one business."""

    _validate_business_id(business_id)

    with business_session(business_id) as session:

        statement = (
            select(ProductVariant)
            .where(
                ProductVariant.business_id == business_id,
                ProductVariant.is_active.is_(True),
            )
            .order_by(ProductVariant.id.desc())
        )

        variants = session.scalars(statement).all()

        return [
            {
                "id": variant.id,
                "product_id": variant.product_id,
                "sku": variant.sku,
                "size": variant.size,
                "color": variant.color,
                "quantity": variant.quantity,
                "stock_quantity": variant.stock_quantity,
                "purchase_price": variant.purchase_price,
                "selling_price": variant.selling_price,
                "low_stock_threshold": variant.low_stock_threshold,
            }
            for variant in variants
        ]


def adjust_stock(
    business_id,
    variant_id,
    adjustment_type,
    amount,
    reason,
):
    """
    Adjust stock for a variant belonging to the specified business.

    Stock changes and inventory movement records are committed
    atomically in one tenant-aware transaction.
    """

    _validate_business_id(business_id)

    if adjustment_type not in {"ADD", "REMOVE", "SET"}:
        raise InventoryError("Invalid stock adjustment type.")

    if not isinstance(amount, int) or isinstance(amount, bool):
        raise InventoryError("Stock quantity must be a whole number.")

    if amount < 0:
        raise InventoryError("Stock quantity cannot be negative.")

    if not isinstance(reason, str) or not reason.strip():
        raise InventoryError("Please provide a reason for the adjustment.")

    reason = reason.strip()

    if len(reason) > 255:
        raise InventoryError("Reason must be 255 characters or fewer.")

    try:
        with business_session(business_id) as session:

            statement = (
                select(ProductVariant)
                .where(
                    ProductVariant.id == variant_id,
                    ProductVariant.business_id == business_id,
                    ProductVariant.is_active.is_(True),
                )
                .with_for_update()
            )

            variant = session.scalars(statement).first()

            if variant is None:
                raise InventoryError(
                    "The selected variant was not found "
                    "or does not belong to this business."
                )

            previous_stock = variant.stock_quantity

            if adjustment_type == "ADD":
                new_stock = previous_stock + amount

            elif adjustment_type == "REMOVE":
                new_stock = previous_stock - amount

            else:
                new_stock = amount

            if new_stock < 0:
                raise InventoryError(
                    f"Insufficient stock. Current stock: {previous_stock}."
                )

            change_quantity = new_stock - previous_stock

            variant.quantity = new_stock
            variant.stock_quantity = new_stock

            if change_quantity != 0:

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
                            :movement_type,
                            :previous_stock,
                            :change_quantity,
                            :new_stock,
                            :reason
                        )
                    """),
                    {
                        "business_id": business_id,
                        "variant_id": variant.id,
                        "movement_type": adjustment_type,
                        "previous_stock": previous_stock,
                        "change_quantity": change_quantity,
                        "new_stock": new_stock,
                        "reason": reason,
                    },
                )

            result = {
                "variant_id": variant.id,
                "sku": variant.sku,
                "movement_type": adjustment_type,
                "previous_stock": previous_stock,
                "change_quantity": change_quantity,
                "new_stock": new_stock,
                "reason": reason,
            }

        return result

    except InventoryError:
        raise

    except SQLAlchemyError as error:
        raise InventoryError(
            "Inventory adjustment failed. No stock changes were committed."
        ) from error