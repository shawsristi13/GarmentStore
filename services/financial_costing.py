"""Costing primitives for VYNTORA's weighted-average inventory method.

All functions are pure and database-independent so they can be unit tested.
Unit costs are kept to four decimal places; monetary line totals are rounded
half-up to two decimal places.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

UNIT_COST_QUANTUM = Decimal("0.0001")
MONEY_QUANTUM = Decimal("0.01")
VALID_COST_STATUSES = {"tracked", "estimated", "unknown"}


def _decimal(value, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a non-negative decimal.")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a non-negative decimal.") from exc
    if not result.is_finite() or result < 0:
        raise ValueError(f"{field_name} must be a non-negative decimal.")
    return result


def _quantity(value, field_name: str, *, allow_zero: bool) -> int:
    if type(value) is not int:
        raise ValueError(f"{field_name} must be a whole number.")
    if value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"{field_name} is outside the permitted range.")
    return value


def normalize_cost_status(status: str | None, has_cost: bool) -> str:
    if not has_cost:
        return "unknown"
    if status not in VALID_COST_STATUSES:
        return "unknown"
    return status


def combine_cost_status(*statuses: str | None) -> str:
    """Return the least certain status represented by the inputs."""
    normalized = [s if s in VALID_COST_STATUSES else "unknown" for s in statuses]
    if not normalized:
        return "unknown"
    if "unknown" in normalized:
        return "unknown"
    if "estimated" in normalized:
        return "estimated"
    return "tracked"


def extended_cost(unit_cost, quantity: int) -> Decimal | None:
    """Calculate a two-decimal extended cost, preserving unknown costs."""
    if unit_cost is None:
        return None
    quantity = _quantity(quantity, "Quantity", allow_zero=True)
    cost = _decimal(unit_cost, "Unit cost")
    return (cost * quantity).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def weighted_average_after_purchase(
    current_quantity: int,
    current_average_cost,
    incoming_quantity: int,
    incoming_unit_cost,
    current_status: str | None = "unknown",
) -> tuple[Decimal | None, str]:
    """Return the moving weighted-average unit cost after a receipt.

    A first receipt after stock reaches zero establishes a tracked cost.
    When existing on-hand stock has no cost basis, the result remains
    unknown rather than falsely assigning the new receipt's cost to old stock.
    """
    current_quantity = _quantity(current_quantity, "Current quantity", allow_zero=True)
    incoming_quantity = _quantity(incoming_quantity, "Incoming quantity", allow_zero=False)
    incoming_cost = _decimal(incoming_unit_cost, "Incoming unit cost")

    if current_quantity == 0:
        return incoming_cost.quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP), "tracked"

    if current_average_cost is None:
        return None, "unknown"

    if current_status not in {"tracked", "estimated"}:
        return None, "unknown"

    current_cost = _decimal(current_average_cost, "Current average cost")
    total_quantity = current_quantity + incoming_quantity
    blended = (
        current_cost * current_quantity + incoming_cost * incoming_quantity
    ) / Decimal(total_quantity)
    status = "estimated" if current_status == "estimated" else "tracked"
    return blended.quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP), status


def weighted_average_after_restock(
    current_quantity: int,
    current_average_cost,
    returned_quantity: int,
    returned_unit_cost,
    current_status: str | None = "unknown",
    returned_status: str | None = "unknown",
) -> tuple[Decimal | None, str]:
    """Blend returned stock back into on-hand inventory at its original cost."""
    current_quantity = _quantity(current_quantity, "Current quantity", allow_zero=True)
    returned_quantity = _quantity(returned_quantity, "Returned quantity", allow_zero=False)

    if returned_unit_cost is None:
        return None, "unknown"

    returned_cost = _decimal(returned_unit_cost, "Returned unit cost")
    returned_status = normalize_cost_status(returned_status, True)

    if current_quantity == 0:
        return returned_cost.quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP), returned_status

    if current_average_cost is None or current_status not in {"tracked", "estimated"}:
        return None, "unknown"

    current_cost = _decimal(current_average_cost, "Current average cost")
    total_quantity = current_quantity + returned_quantity
    blended = (
        current_cost * current_quantity + returned_cost * returned_quantity
    ) / Decimal(total_quantity)
    status = combine_cost_status(current_status, returned_status)
    return blended.quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP), status
