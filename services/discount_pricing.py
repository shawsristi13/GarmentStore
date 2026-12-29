from decimal import Decimal, InvalidOperation


CENT = Decimal("0.01")
ONE_HUNDRED = Decimal("100")


def _to_cents(value, field_name):
    """
    Convert a monetary amount to integer paise.

    Rejects negative, non-finite and fractional-paise values.
    """

    if isinstance(value, bool):
        raise ValueError(f"Invalid {field_name}.")

    try:
        amount = Decimal(str(value))

    except (ValueError, TypeError, InvalidOperation):
        raise ValueError(f"Invalid {field_name}.")

    if not amount.is_finite() or amount < 0:
        raise ValueError(
            f"{field_name} must be non-negative and finite."
        )

    try:
        rounded = amount.quantize(CENT)

    except InvalidOperation:
        raise ValueError(f"Invalid {field_name}.")

    if amount != rounded:
        raise ValueError(
            f"{field_name} cannot contain fractional paise."
        )

    return int(rounded * ONE_HUNDRED)


def _positive_int(value, field_name):
    """Validate a strictly positive integer."""

    if type(value) is not int or value <= 0:
        raise ValueError(
            f"{field_name} must be a positive integer."
        )

    return value


def _nonnegative_int(value, field_name):
    """Validate a non-negative integer."""

    if type(value) is not int or value < 0:
        raise ValueError(
            f"{field_name} must be a non-negative integer."
        )

    return value


def _from_cents(value):
    """Convert integer paise into a two-decimal Decimal."""

    return (
        Decimal(value) / ONE_HUNDRED
    ).quantize(CENT)


def calculate_sale_item_slice(
    *,
    sold_quantity,
    selling_price,
    line_subtotal,
    line_discount,
    consumed_before,
    quantity,
):
    """
    Calculate the discounted financial value of a specific
    quantity of units from an original sale item.

    Uses deterministic integer-paise allocation.

    Args:
        sold_quantity:
            Original quantity sold.

        selling_price:
            Original unit selling price.

        line_subtotal:
            Original sale item subtotal before discount.

        line_discount:
            Total discount allocated to this sale item.

        consumed_before:
            Number of units already returned or exchanged.

        quantity:
            Number of units being returned or exchanged now.

    Returns:
        {
            "gross_amount": Decimal,
            "discount_amount": Decimal,
            "net_amount": Decimal,
        }

    The allocated values always reconcile exactly to the
    original sale item's financial totals.
    """

    # --------------------------------------------------------
    # 1. VALIDATE QUANTITIES
    # --------------------------------------------------------

    sold_quantity = _positive_int(
        sold_quantity,
        "Sold quantity",
    )

    consumed_before = _nonnegative_int(
        consumed_before,
        "Previously consumed quantity",
    )

    quantity = _positive_int(
        quantity,
        "Transaction quantity",
    )

    if consumed_before + quantity > sold_quantity:
        raise ValueError(
            "Transaction quantity exceeds the remaining "
            "eligible sale quantity."
        )

    # --------------------------------------------------------
    # 2. CONVERT MONEY TO INTEGER PAISE
    # --------------------------------------------------------

    unit_price_cents = _to_cents(
        selling_price,
        "Selling price",
    )

    subtotal_cents = _to_cents(
        line_subtotal,
        "Line subtotal",
    )

    discount_cents = _to_cents(
        line_discount,
        "Line discount",
    )

    # --------------------------------------------------------
    # 3. VERIFY ORIGINAL SALE ITEM TOTALS
    # --------------------------------------------------------

    expected_subtotal = (
        unit_price_cents * sold_quantity
    )

    if subtotal_cents != expected_subtotal:
        raise ValueError(
            "Sale item subtotal does not match its "
            "unit selling price and quantity."
        )

    if discount_cents > subtotal_cents:
        raise ValueError(
            "Sale item discount exceeds its subtotal."
        )

    net_subtotal_cents = (
        subtotal_cents - discount_cents
    )

    # --------------------------------------------------------
    # 4. ALLOCATE NET VALUE ACROSS ORIGINAL UNITS
    # --------------------------------------------------------

    base_unit_cents, remainder_cents = divmod(
        net_subtotal_cents,
        sold_quantity,
    )

    def cumulative_value(unit_count):
        """
        Calculate the cumulative net value of the first
        unit_count units.

        Remaining paise are assigned deterministically to
        the earliest units.
        """

        return (
            unit_count * base_unit_cents
            + min(unit_count, remainder_cents)
        )

    # --------------------------------------------------------
    # 5. CALCULATE THE REQUESTED UNIT SLICE
    # --------------------------------------------------------

    start = consumed_before
    end = consumed_before + quantity

    net_amount_cents = (
        cumulative_value(end)
        - cumulative_value(start)
    )

    gross_amount_cents = (
        unit_price_cents * quantity
    )

    discount_amount_cents = (
        gross_amount_cents - net_amount_cents
    )

    if (
        discount_amount_cents < 0
        or net_amount_cents < 0
    ):
        raise ValueError(
            "Discounted item value reconciliation failed."
        )

    # --------------------------------------------------------
    # 6. RETURN RECONCILED VALUES
    # --------------------------------------------------------

    gross_amount = _from_cents(
        gross_amount_cents
    )

    discount_amount = _from_cents(
        discount_amount_cents
    )

    net_amount = _from_cents(
        net_amount_cents
    )

    if (
        gross_amount - discount_amount
        != net_amount
    ):
        raise ValueError(
            "Discounted item values do not reconcile."
        )

    return {
        "gross_amount": gross_amount,
        "discount_amount": discount_amount,
        "net_amount": net_amount,
    }