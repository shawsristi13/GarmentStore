from datetime import datetime, time, timedelta
from uuid import UUID

import pandas as pd
from sqlalchemy import text

from database.tenant import business_connection


def _validate_business_id(business_id):
    try:
        return UUID(str(business_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid business context is required.")


def _date_range(start_date=None, end_date=None):
    """Build an inclusive date range with an exclusive end timestamp."""

    if start_date and end_date and start_date > end_date:
        raise ValueError("Start date cannot be after end date.")

    start = (
        datetime.combine(start_date, time.min)
        if start_date
        else None
    )

    end = (
        datetime.combine(
            end_date + timedelta(days=1),
            time.min,
        )
        if end_date
        else None
    )

    return start, end


def _range_conditions(column_name):
    """Date conditions for trusted internal SQL column names."""

    return f"""
        (:start_date IS NULL OR {column_name} >= :start_date)
        AND (:end_date IS NULL OR {column_name} < :end_date)
    """


def _range_params(business_id, start_date=None, end_date=None):
    start, end = _date_range(start_date, end_date)

    return {
        "business_id": str(_validate_business_id(business_id)),
        "start_date": start,
        "end_date": end,
    }


def _fetch_dataframe(query, params=None):
    """Execute a read-only report query within a tenant transaction."""

    params = params or {}

    if "business_id" not in params:
        raise ValueError("A valid business context is required.")

    business_id = _validate_business_id(params["business_id"])

    with business_connection(business_id) as connection:
        result = connection.execute(
            text(query),
            params,
        )

        return pd.DataFrame(
            result.fetchall(),
            columns=result.keys(),
        )


def get_sales_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Return sales totals and transaction counts."""

    query = f"""
        SELECT
            COUNT(*) AS transaction_count,
            COALESCE(SUM(subtotal), 0) AS subtotal,
            COALESCE(SUM(discount), 0) AS discount,
            COALESCE(SUM(total_amount), 0) AS total_sales,
            COALESCE(AVG(total_amount), 0) AS average_sale
        FROM public.sales
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("sale_date")}
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_daily_sales(
    business_id,
    start_date=None,
    end_date=None,
):
    """Group sales by calendar date."""

    query = f"""
        SELECT
            sale_date::date AS sale_day,
            COUNT(*) AS transaction_count,
            COALESCE(SUM(discount), 0) AS discount,
            COALESCE(SUM(total_amount), 0) AS total_sales
        FROM public.sales
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("sale_date")}
        GROUP BY sale_date::date
        ORDER BY sale_day
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_purchase_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Summarize purchases belonging to one business."""

    query = f"""
        SELECT
            COUNT(*) AS purchase_count,
            COALESCE(SUM(total_amount), 0) AS total_purchases
        FROM public.purchases
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("purchase_date")}
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_expense_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Summarize expenses by category."""

    query = f"""
        SELECT
            category,
            COUNT(*) AS expense_count,
            COALESCE(SUM(amount), 0) AS total_amount
        FROM public.expenses
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("expense_date")}
        GROUP BY category
        ORDER BY total_amount DESC, category
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_return_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Summarize recorded returns and refunds."""

    query = f"""
        SELECT
            COUNT(*) AS return_count,
            COALESCE(SUM(refund_amount), 0) AS recorded_refunds
        FROM public.sales_returns
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("return_date")}
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_exchange_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Summarize exchanges and recorded payment differences."""

    query = f"""
        SELECT
            COUNT(*) AS exchange_count,
            COALESCE(SUM(additional_payment), 0)
                AS additional_payments,
            COALESCE(SUM(refund_amount), 0)
                AS recorded_refunds
        FROM public.exchanges
        WHERE business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("exchange_date")}
    """

    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )


def get_inventory_summary(business_id):
    """Summarize active inventory and stock valuation."""

    query = """
        SELECT
            COUNT(*) AS variant_count,
            COUNT(DISTINCT pv.unit_of_measure) AS unit_type_count,

            COALESCE(
                SUM(
                    GREATEST(pv.stock_quantity, 0)
                    * CASE
                        WHEN pv.average_cost_status = 'tracked'
                        THEN COALESCE(pv.average_cost, 0)
                        ELSE 0
                      END
                ),
                0
            ) AS tracked_stock_cost_value,

            COALESCE(
                SUM(
                    GREATEST(pv.stock_quantity, 0)
                    * CASE
                        WHEN pv.average_cost_status = 'estimated'
                        THEN COALESCE(pv.average_cost, 0)
                        ELSE 0
                      END
                ),
                0
            ) AS estimated_stock_cost_value,

            COALESCE(
                SUM(
                    GREATEST(pv.stock_quantity, 0)
                    * CASE
                        WHEN pv.average_cost_status IN ('tracked', 'estimated')
                        THEN COALESCE(pv.average_cost, 0)
                        ELSE 0
                      END
                ),
                0
            ) AS stock_cost_value,

            COALESCE(
                SUM(
                    GREATEST(pv.stock_quantity, 0)
                    * pv.selling_price
                ),
                0
            ) AS potential_retail_value,

            COUNT(*) FILTER (
                WHERE pv.stock_quantity <= 0
            ) AS out_of_stock_variants,

            COUNT(*) FILTER (
                WHERE pv.stock_quantity > 0
                  AND pv.stock_quantity <= pv.low_stock_threshold
            ) AS low_stock_variants,

            COUNT(*) FILTER (
                WHERE pv.stock_quantity > 0
                  AND (pv.average_cost IS NULL OR pv.average_cost_status = 'unknown')
            ) AS unknown_cost_variants,

            COUNT(*) FILTER (
                WHERE pv.stock_quantity > 0
                  AND pv.average_cost IS NOT NULL
                  AND pv.average_cost_status = 'estimated'
            ) AS estimated_cost_variants

        FROM public.product_variants pv

        JOIN public.products p
          ON p.id = pv.product_id
         AND p.business_id = pv.business_id

        WHERE pv.business_id = CAST(:business_id AS UUID)
          AND p.business_id = CAST(:business_id AS UUID)
          AND pv.is_active = TRUE
          AND p.is_active = TRUE
    """

    return _fetch_dataframe(
        query,
        {
            "business_id": str(_validate_business_id(business_id)),
        },
    )


def get_low_stock_report(business_id):
    """List low-stock variants belonging to one business."""

    query = """
        SELECT
            p.id AS product_id,
            p.name AS product_name,
            p.category,
            p.brand,
            pv.id AS variant_id,
            pv.sku,
            pv.size,
            pv.color,
            pv.attributes,
            pv.unit_of_measure,
            pv.stock_quantity,
            pv.low_stock_threshold,
            pv.purchase_price,
            pv.selling_price

        FROM public.product_variants pv

        JOIN public.products p
          ON p.id = pv.product_id
         AND p.business_id = pv.business_id

        WHERE pv.business_id = CAST(:business_id AS UUID)
          AND p.business_id = CAST(:business_id AS UUID)
          AND pv.is_active = TRUE
          AND p.is_active = TRUE
          AND pv.stock_quantity <= pv.low_stock_threshold

        ORDER BY
            pv.stock_quantity ASC,
            p.name,
            pv.size,
            pv.color
    """

    return _fetch_dataframe(
        query,
        {
            "business_id": str(_validate_business_id(business_id)),
        },
    )


def get_top_selling_products(
    business_id,
    start_date=None,
    end_date=None,
    limit=10,
):
    """List the best-selling variants for one business."""

    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")

    query = f"""
        SELECT
            p.name AS product_name,
            p.category,
            pv.sku,
            pv.size,
            pv.color,
            pv.attributes,
            pv.unit_of_measure,
            SUM(si.quantity) AS units_sold,
            SUM(si.subtotal) AS recorded_item_sales

        FROM public.sale_items si

        JOIN public.sales s
          ON s.id = si.sale_id
         AND s.business_id = si.business_id

        JOIN public.product_variants pv
          ON pv.id = si.variant_id
         AND pv.business_id = si.business_id

        JOIN public.products p
          ON p.id = pv.product_id
         AND p.business_id = pv.business_id

        WHERE si.business_id = CAST(:business_id AS UUID)
          AND s.business_id = CAST(:business_id AS UUID)
          AND pv.business_id = CAST(:business_id AS UUID)
          AND p.business_id = CAST(:business_id AS UUID)
          AND {_range_conditions("s.sale_date")}

        GROUP BY
            p.name,
            p.category,
            pv.sku,
            pv.size,
            pv.color,
            pv.attributes,
            pv.unit_of_measure

        ORDER BY
            recorded_item_sales DESC,
            units_sold DESC

        LIMIT :limit
    """

    params = _range_params(
        business_id,
        start_date,
        end_date,
    )

    params["limit"] = limit

    return _fetch_dataframe(query, params)


def get_inventory_quantity_by_unit(business_id):
    """Return on-hand quantity grouped by its unit of measure."""

    query = """
        SELECT
            pv.unit_of_measure,
            COALESCE(SUM(GREATEST(pv.stock_quantity, 0)), 0) AS quantity
        FROM public.product_variants pv
        JOIN public.products p
          ON p.id = pv.product_id
         AND p.business_id = pv.business_id
        WHERE pv.business_id = CAST(:business_id AS UUID)
          AND p.business_id = CAST(:business_id AS UUID)
          AND pv.is_active = TRUE
          AND p.is_active = TRUE
        GROUP BY pv.unit_of_measure
        ORDER BY pv.unit_of_measure
    """

    return _fetch_dataframe(
        query,
        {"business_id": str(_validate_business_id(business_id))},
    )


def get_financial_performance_summary(
    business_id,
    start_date=None,
    end_date=None,
):
    """Reconcile revenue and weighted-average COGS for one business period.

    COGS is reported as complete only when every sale/return/exchange cost
    component in the period has a captured snapshot. Historical rows whose
    costs predate this feature remain unknown; their costs are never guessed.
    """
    query = f"""
        WITH sales_period AS (
            SELECT
                COALESCE(SUM(total_amount), 0) AS gross_sales,
                COUNT(*) AS sales_count
            FROM public.sales
            WHERE business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("sale_date")}
        ),
        returns_period AS (
            SELECT
                COALESCE(SUM(refund_amount), 0) AS customer_refunds,
                COUNT(*) AS return_count
            FROM public.sales_returns
            WHERE business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("return_date")}
        ),
        exchanges_period AS (
            SELECT
                COALESCE(SUM(additional_payment), 0) AS exchange_additional_payments,
                COALESCE(SUM(refund_amount), 0) AS exchange_refunds,
                COUNT(*) AS exchange_count
            FROM public.exchanges
            WHERE business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("exchange_date")}
        ),
        expenses_period AS (
            SELECT COALESCE(SUM(amount), 0) AS operating_expenses
            FROM public.expenses
            WHERE business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("expense_date")}
        ),
        sale_costs AS (
            SELECT
                COALESCE(SUM(si.cogs_amount), 0) AS sale_cogs,
                COUNT(*) FILTER (
                    WHERE si.cogs_amount IS NULL OR si.costing_status = 'unknown'
                ) AS unknown_components,
                COUNT(*) FILTER (
                    WHERE si.cogs_amount IS NOT NULL
                      AND si.costing_status = 'estimated'
                ) AS estimated_components
            FROM public.sale_items si
            JOIN public.sales s
              ON s.id = si.sale_id
             AND s.business_id = si.business_id
            WHERE si.business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("s.sale_date")}
        ),
        return_costs AS (
            SELECT
                COALESCE(SUM(
                    CASE WHEN sri.restock THEN sri.cogs_reversal_amount ELSE 0 END
                ), 0) AS return_cogs_reversed,
                COUNT(*) FILTER (
                    WHERE sri.restock
                      AND (sri.cogs_reversal_amount IS NULL OR sri.costing_status = 'unknown')
                ) AS unknown_components,
                COUNT(*) FILTER (
                    WHERE sri.restock
                      AND sri.cogs_reversal_amount IS NOT NULL
                      AND sri.costing_status = 'estimated'
                ) AS estimated_components
            FROM public.sales_return_items sri
            JOIN public.sales_returns sr
              ON sr.id = sri.return_id
             AND sr.business_id = sri.business_id
            WHERE sri.business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("sr.return_date")}
        ),
        exchange_costs AS (
            SELECT
                COALESCE(SUM(ei.original_cogs_reversal_amount), 0)
                    AS exchange_original_cogs_reversed,
                COALESCE(SUM(ei.replacement_cogs_amount), 0)
                    AS exchange_replacement_cogs,
                (
                    COUNT(*) FILTER (
                        WHERE ei.original_cogs_reversal_amount IS NULL
                           OR ei.original_costing_status = 'unknown'
                    )
                    + COUNT(*) FILTER (
                        WHERE ei.replacement_cogs_amount IS NULL
                           OR ei.replacement_costing_status = 'unknown'
                    )
                ) AS unknown_components,
                (
                    COUNT(*) FILTER (
                        WHERE ei.original_cogs_reversal_amount IS NOT NULL
                          AND ei.original_costing_status = 'estimated'
                    )
                    + COUNT(*) FILTER (
                        WHERE ei.replacement_cogs_amount IS NOT NULL
                          AND ei.replacement_costing_status = 'estimated'
                    )
                ) AS estimated_components
            FROM public.exchange_items ei
            JOIN public.exchanges e
              ON e.id = ei.exchange_id
             AND e.business_id = ei.business_id
            WHERE ei.business_id = CAST(:business_id AS UUID)
              AND {_range_conditions("e.exchange_date")}
        ),
        combined AS (
            SELECT
                sp.gross_sales,
                rp.customer_refunds,
                ep.exchange_additional_payments,
                ep.exchange_refunds,
                (sp.gross_sales - rp.customer_refunds
                    + ep.exchange_additional_payments - ep.exchange_refunds)
                    AS net_revenue,
                sc.sale_cogs,
                rc.return_cogs_reversed,
                ec.exchange_original_cogs_reversed,
                ec.exchange_replacement_cogs,
                (sc.sale_cogs - rc.return_cogs_reversed
                    - ec.exchange_original_cogs_reversed
                    + ec.exchange_replacement_cogs) AS known_net_cogs,
                (sc.unknown_components + rc.unknown_components
                    + ec.unknown_components) AS unknown_cost_components,
                (sc.estimated_components + rc.estimated_components
                    + ec.estimated_components) AS estimated_cost_components,
                xp.operating_expenses,
                sp.sales_count,
                rp.return_count,
                ep.exchange_count
            FROM sales_period sp
            CROSS JOIN returns_period rp
            CROSS JOIN exchanges_period ep
            CROSS JOIN expenses_period xp
            CROSS JOIN sale_costs sc
            CROSS JOIN return_costs rc
            CROSS JOIN exchange_costs ec
        )
        SELECT
            *,
            CASE WHEN unknown_cost_components = 0
                 THEN known_net_cogs ELSE NULL END AS net_cogs,
            CASE WHEN unknown_cost_components = 0
                 THEN net_revenue - known_net_cogs ELSE NULL END AS gross_profit,
            CASE WHEN unknown_cost_components = 0
                 THEN net_revenue - known_net_cogs - operating_expenses
                 ELSE NULL END AS operating_profit,
            CASE
                WHEN unknown_cost_components > 0 THEN 'incomplete'
                WHEN estimated_cost_components > 0 THEN 'estimated'
                ELSE 'tracked'
            END AS costing_confidence
        FROM combined
    """
    return _fetch_dataframe(
        query,
        _range_params(business_id, start_date, end_date),
    )
