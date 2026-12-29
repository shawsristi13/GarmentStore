from sqlalchemy import select, func

from database.models import (
    SalesReturn,
    SalesReturnItem,
    Exchange,
    ExchangeItem,
)


def get_remaining_quantity(
    session,
    business_id,
    sale_id,
    sale_item_id,
    sold_quantity,
):
    """
    Calculate the quantity still eligible for return or exchange.

    Previous returns and exchanges are both deducted.

    The caller must lock the original Sale row before calling
    this function to serialize return/exchange operations.
    """

    # ------------------------------------------
    # VALIDATE INPUT
    # ------------------------------------------

    try:
        sold_quantity = int(sold_quantity)

    except (TypeError, ValueError, OverflowError):
        raise ValueError("Invalid original sold quantity.")

    if sold_quantity <= 0:
        raise ValueError(
            "Original sold quantity must be greater than zero."
        )

    # ------------------------------------------
    # CALCULATE PREVIOUSLY RETURNED QUANTITY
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
            (SalesReturn.id == SalesReturnItem.return_id)
            & (SalesReturn.business_id == SalesReturnItem.business_id),
        )
        .where(
            SalesReturn.business_id == business_id,
            SalesReturn.sale_id == sale_id,
            SalesReturnItem.business_id == business_id,
            SalesReturnItem.sale_item_id == sale_item_id,
        )
    ).scalar_one()

    # ------------------------------------------
    # CALCULATE PREVIOUSLY EXCHANGED QUANTITY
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
            (Exchange.id == ExchangeItem.exchange_id)
            & (Exchange.business_id == ExchangeItem.business_id),
        )
        .where(
            Exchange.business_id == business_id,
            Exchange.sale_id == sale_id,
            ExchangeItem.business_id == business_id,
            ExchangeItem.original_sale_item_id == sale_item_id,
        )
    ).scalar_one()

    # ------------------------------------------
    # CALCULATE REMAINING QUANTITY
    # ------------------------------------------

    returned_quantity = int(returned_quantity or 0)
    exchanged_quantity = int(exchanged_quantity or 0)

    remaining_quantity = (
        sold_quantity
        - returned_quantity
        - exchanged_quantity
    )

    if remaining_quantity < 0:
        raise ValueError(
            "Existing returns and exchanges exceed the original "
            "sold quantity. Manual investigation is required."
        )

    return remaining_quantity