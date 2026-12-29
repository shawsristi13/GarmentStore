import unittest
from decimal import Decimal

from services.financial_costing import (
    combine_cost_status,
    extended_cost,
    weighted_average_after_purchase,
    weighted_average_after_restock,
)


class WeightedAverageCostTests(unittest.TestCase):
    def test_first_purchase_after_zero_stock_establishes_tracked_cost(self):
        cost, status = weighted_average_after_purchase(
            0, None, 4, Decimal("12.50"), "unknown"
        )
        self.assertEqual(cost, Decimal("12.5000"))
        self.assertEqual(status, "tracked")

    def test_weighted_average_blends_existing_and_incoming_stock(self):
        cost, status = weighted_average_after_purchase(
            5, Decimal("10.0000"), 3, Decimal("14.0000"), "tracked"
        )
        self.assertEqual(cost, Decimal("11.5000"))
        self.assertEqual(status, "tracked")

    def test_estimated_opening_cost_remains_estimated_after_purchase(self):
        cost, status = weighted_average_after_purchase(
            5, Decimal("10.0000"), 3, Decimal("14.0000"), "estimated"
        )
        self.assertEqual(cost, Decimal("11.5000"))
        self.assertEqual(status, "estimated")

    def test_unknown_existing_stock_does_not_get_falsely_costed(self):
        cost, status = weighted_average_after_purchase(
            5, None, 3, Decimal("14.00"), "unknown"
        )
        self.assertIsNone(cost)
        self.assertEqual(status, "unknown")

    def test_restock_blends_at_original_sale_cost(self):
        cost, status = weighted_average_after_restock(
            4, Decimal("10.0000"), 2, Decimal("12.0000"), "tracked", "estimated"
        )
        self.assertEqual(cost, Decimal("10.6667"))
        self.assertEqual(status, "estimated")

    def test_restock_with_unknown_historical_cost_marks_average_unknown(self):
        cost, status = weighted_average_after_restock(
            4, Decimal("10.0000"), 1, None, "estimated", "unknown"
        )
        self.assertIsNone(cost)
        self.assertEqual(status, "unknown")

    def test_restock_into_zero_quantity_uses_returned_cost(self):
        cost, status = weighted_average_after_restock(
            0, Decimal("99.0000"), 1, Decimal("15.25"), "estimated", "tracked"
        )
        self.assertEqual(cost, Decimal("15.2500"))
        self.assertEqual(status, "tracked")

    def test_extended_cost_rounds_half_up(self):
        self.assertEqual(extended_cost(Decimal("1.005"), 1), Decimal("1.01"))

    def test_extended_cost_preserves_unknown(self):
        self.assertIsNone(extended_cost(None, 3))

    def test_cost_status_uses_least_certain_input(self):
        self.assertEqual(combine_cost_status("tracked", "estimated"), "estimated")
        self.assertEqual(combine_cost_status("estimated", "unknown"), "unknown")
        self.assertEqual(combine_cost_status("tracked", "tracked"), "tracked")


if __name__ == "__main__":
    unittest.main()
