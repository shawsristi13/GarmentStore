import pandas as pd
import streamlit as st

from ui.cards import render_table_cards


from ui.mobile import inject_mobile_styles
from datetime import date, timedelta
from decimal import Decimal

from services.page_guard import require_page_context

from services.reports import (
    get_sales_summary,
    get_daily_sales,
    get_purchase_summary,
    get_expense_summary,
    get_return_summary,
    get_exchange_summary,
    get_financial_performance_summary,
    get_inventory_summary,
    get_inventory_quantity_by_unit,
    get_low_stock_report,
    get_top_selling_products,
)


st.set_page_config(
    page_title="Reports | VYNTORA",
    page_icon="📊",
    layout="wide",
)

inject_mobile_styles()


# ---------------------------------------------------------
# AUTHENTICATION AND BUSINESS CONTEXT
# ---------------------------------------------------------

context = require_page_context()

user = context.user
business = context.business
role = context.role

BUSINESS_ID = str(business.id)


st.title("📊 Reports & Analytics")

st.caption(
    "Review sales, purchases, expenses, inventory, returns, "
    "and exchanges for your business."
)


# ---------------------------------------------------------
# HELPER FUNCTIONS
# ---------------------------------------------------------

def money(value):
    if value is None or pd.isna(value):
        value = 0

    return f"₹{float(value):,.2f}"


def first_value(dataframe, column, default=0):

    if dataframe.empty or column not in dataframe.columns:
        return default

    value = dataframe.iloc[0][column]

    return default if pd.isna(value) else value


def show_csv_download(
    dataframe,
    filename,
    label="Download CSV",
):

    if dataframe.empty:
        st.info("No data available to export.")
        return

    st.download_button(
        label=label,
        data=dataframe.to_csv(
            index=False
        ).encode("utf-8-sig"),
        file_name=filename,
        mime="text/csv",
    )


# ---------------------------------------------------------
# DATE FILTERS
# ---------------------------------------------------------

st.subheader("Reporting Period")

date_col1, date_col2 = st.columns(2)

with date_col1:
    start_date = st.date_input(
        "Start date",
        value=date.today() - timedelta(days=30),
        key="report_start_date",
    )

with date_col2:
    end_date = st.date_input(
        "End date",
        value=date.today(),
        key="report_end_date",
    )


if start_date > end_date:
    st.error("The start date cannot be after the end date.")
    st.stop()


st.caption(
    f"Showing records from {start_date.strftime('%d %b %Y')} "
    f"to {end_date.strftime('%d %b %Y')}."
)

st.divider()


# ---------------------------------------------------------
# LOAD REPORT DATA
# ---------------------------------------------------------

try:

    sales = get_sales_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    daily_sales = get_daily_sales(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    purchases = get_purchase_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    expenses = get_expense_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    returns = get_return_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    exchanges = get_exchange_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    financial_performance = get_financial_performance_summary(
        BUSINESS_ID,
        start_date,
        end_date,
    )

    inventory = get_inventory_summary(
        BUSINESS_ID
    )

    inventory_by_unit = get_inventory_quantity_by_unit(
        BUSINESS_ID
    )

    low_stock = get_low_stock_report(
        BUSINESS_ID
    )

    top_products = get_top_selling_products(
        BUSINESS_ID,
        start_date,
        end_date,
        limit=10,
    )

except Exception:
    st.error(
        "Unable to load reports from the database. "
        "Check the application terminal for details."
    )
    st.stop()


# ---------------------------------------------------------
# SALES OVERVIEW
# ---------------------------------------------------------

st.header("💰 Sales Overview")

total_sales = first_value(sales, "total_sales")
transaction_count = int(
    first_value(sales, "transaction_count")
)
average_sale = first_value(sales, "average_sale")
total_discount = first_value(sales, "discount")


col1, col2, col3, col4 = st.columns(4)

col1.metric("Total Sales", money(total_sales))
col2.metric("Transactions", f"{transaction_count:,}")
col3.metric("Average Sale", money(average_sale))
col4.metric("Discounts", money(total_discount))


st.subheader("Daily Sales")

if not daily_sales.empty:

    chart_data = daily_sales.copy()

    chart_data["sale_day"] = pd.to_datetime(
        chart_data["sale_day"]
    )

    chart_data = chart_data.set_index("sale_day")

    st.line_chart(
        chart_data[["total_sales"]],
        x_label="Date",
        y_label="Sales (₹)",
    )

    display_daily = daily_sales.copy()

    display_daily["sale_day"] = pd.to_datetime(
        display_daily["sale_day"]
    ).dt.strftime("%d-%m-%Y")

    display_daily = display_daily.rename(
        columns={
            "sale_day": "Date",
            "transaction_count": "Transactions",
            "discount": "Discount (₹)",
            "total_sales": "Sales (₹)",
        }
    )

    render_table_cards(
            display_daily,
            key="10_Reports_table_1",
        )

    show_csv_download(
        display_daily,
        "daily_sales_report.csv",
    )

else:
    st.info("No sales found for this reporting period.")


# ---------------------------------------------------------
# PURCHASES AND EXPENSES
# ---------------------------------------------------------

st.divider()

st.header("🛒 Purchases & Expenses")

purchase_count = int(
    first_value(purchases, "purchase_count")
)

purchase_total = first_value(
    purchases,
    "total_purchases",
)

expense_total = sum(
    (
        Decimal(str(value))
        for value in expenses.get(
            "total_amount",
            pd.Series(dtype=object),
        )
    ),
    Decimal("0.00"),
)


col1, col2, col3 = st.columns(3)

col1.metric(
    "Purchase Transactions",
    f"{purchase_count:,}",
)

col2.metric(
    "Total Purchases",
    money(purchase_total),
)

col3.metric(
    "Total Expenses",
    money(expense_total),
)


left, right = st.columns(2)

with left:

    st.subheader("Purchase Summary")

    purchase_display = purchases.rename(
        columns={
            "purchase_count": "Purchase Transactions",
            "total_purchases": "Total Purchases (₹)",
        }
    )

    render_table_cards(
            purchase_display,
            key="10_Reports_table_2",
        )

    show_csv_download(
        purchase_display,
        "purchase_summary.csv",
    )


with right:

    st.subheader("Expenses by Category")

    if not expenses.empty:

        expense_display = expenses.rename(
            columns={
                "category": "Category",
                "expense_count": "Number of Expenses",
                "total_amount": "Total Amount (₹)",
            }
        )

        render_table_cards(
            expense_display,
            key="10_Reports_table_3",
        )

        st.bar_chart(
            expenses.set_index("category")[["total_amount"]],
            x_label="Category",
            y_label="Amount (₹)",
        )

        show_csv_download(
            expense_display,
            "expenses_by_category.csv",
        )

    else:
        st.info(
            "No expenses found for this reporting period."
        )


# ---------------------------------------------------------
# INVENTORY
# ---------------------------------------------------------

st.divider()

st.header("📦 Inventory Report")

unit_type_count = int(
    first_value(inventory, "unit_type_count")
)

variant_count = int(
    first_value(inventory, "variant_count")
)

stock_cost = first_value(
    inventory,
    "stock_cost_value",
)
tracked_stock_cost = first_value(
    inventory,
    "tracked_stock_cost_value",
)
estimated_stock_cost = first_value(
    inventory,
    "estimated_stock_cost_value",
)

retail_value = first_value(
    inventory,
    "potential_retail_value",
)

out_of_stock = int(
    first_value(inventory, "out_of_stock_variants")
)

low_stock_count = int(
    first_value(inventory, "low_stock_variants")
)
unknown_cost_variants = int(
    first_value(inventory, "unknown_cost_variants")
)
estimated_cost_variants = int(
    first_value(inventory, "estimated_cost_variants")
)


col1, col2, col3, col4 = st.columns(4)

col1.metric("Active Variants", f"{variant_count:,}")
col2.metric("Unit Types", f"{unit_type_count:,}")
col3.metric("Tracked Inventory Cost", money(tracked_stock_cost))
col4.metric("Estimated Inventory Cost", money(estimated_stock_cost))

col1, col2, col3 = st.columns(3)
col1.metric(
    "Total Valued Inventory Cost",
    money(stock_cost),
    help="Combines tracked and estimated inventory costs. It excludes inventory with unknown cost.",
)

if not inventory_by_unit.empty:
    st.subheader("On-hand Quantity by Unit")
    unit_display = inventory_by_unit.rename(
        columns={
            "unit_of_measure": "Unit of Measure",
            "quantity": "On-hand Quantity",
        }
    )
    render_table_cards(
            unit_display,
            key="10_Reports_table_4",
        )


col1.metric("Potential Retail Value", money(retail_value))
col2.metric("Low-Stock Variants", f"{low_stock_count:,}")
col3.metric("Out-of-Stock Variants", f"{out_of_stock:,}")


st.caption(
    "Tracked inventory cost includes only costs marked tracked. Estimated "
    "inventory cost uses estimated opening costs. Total valued inventory "
    "cost combines both categories and excludes inventory with unknown cost. "
    "Potential retail value assumes every available unit sells at its current "
    "selling price. None of these figures represents realized profit."
)
if estimated_cost_variants:
    st.info(
        f"{estimated_cost_variants} in-stock variant(s) use estimated "
        "opening costs. The estimated inventory cost is not fully "
        "invoice-backed and should not be treated as a confirmed historical cost."
    )
if unknown_cost_variants:
    st.warning(
        f"{unknown_cost_variants} in-stock variant(s) have unknown cost "
        "and are excluded from tracked and estimated inventory valuation."
    )


st.subheader("Low-Stock Items")

if not low_stock.empty:

    low_stock_display = low_stock.rename(
        columns={
            "product_name": "Product",
            "category": "Category",
            "brand": "Brand",
            "sku": "SKU",
            "size": "Size",
            "color": "Colour / Model",
            "attributes": "Other Attributes",
            "unit_of_measure": "Unit",
            "stock_quantity": "Current Stock",
            "low_stock_threshold": "Low-Stock Threshold",
            "purchase_price": "Purchase Price (₹)",
            "selling_price": "Selling Price (₹)",
        }
    )

    render_table_cards(
            low_stock_display,
            key="10_Reports_table_5",
        )

    show_csv_download(
        low_stock_display,
        "low_stock_report.csv",
    )

else:

    st.success(
        "No active variants are currently at or below "
        "their stock threshold."
    )


# ---------------------------------------------------------
# TOP-SELLING PRODUCTS
# ---------------------------------------------------------

st.divider()

st.header("🏆 Top-Selling Products")

if not top_products.empty:

    top_display = top_products.rename(
        columns={
            "product_name": "Product",
            "category": "Category",
            "sku": "SKU",
            "size": "Size",
            "color": "Colour / Model",
            "attributes": "Other Attributes",
            "unit_of_measure": "Unit",
            "units_sold": "Units Sold",
            "recorded_item_sales": "Recorded Item Sales (₹)",
        }
    )

    render_table_cards(
            top_display,
            key="10_Reports_table_6",
        )

    st.bar_chart(
        top_products.set_index("product_name")[["units_sold"]],
        x_label="Product",
        y_label="Units Sold",
    )

    show_csv_download(
        top_display,
        "top_selling_products.csv",
    )

else:

    st.info(
        "No product sales found for this reporting period."
    )


# ---------------------------------------------------------
# RETURNS AND EXCHANGES
# ---------------------------------------------------------

st.divider()

st.header("🔄 Returns & Exchanges")

return_count = int(
    first_value(returns, "return_count")
)

refund_total = first_value(
    returns,
    "recorded_refunds",
)

exchange_count = int(
    first_value(exchanges, "exchange_count")
)

additional_payments = first_value(
    exchanges,
    "additional_payments",
)

exchange_refunds = first_value(
    exchanges,
    "recorded_refunds",
)


col1, col2, col3 = st.columns(3)

col1.metric(
    "Return Transactions",
    f"{return_count:,}",
)

col2.metric(
    "Recorded Return Refunds",
    money(refund_total),
)

col3.metric(
    "Exchange Transactions",
    f"{exchange_count:,}",
)


col1, col2 = st.columns(2)

col1.metric(
    "Exchange Additional Payments",
    money(additional_payments),
)

col2.metric(
    "Exchange Recorded Refunds",
    money(exchange_refunds),
)


returns_display = returns.rename(
    columns={
        "return_count": "Return Transactions",
        "recorded_refunds": "Recorded Refunds (₹)",
    }
)

exchanges_display = exchanges.rename(
    columns={
        "exchange_count": "Exchange Transactions",
        "additional_payments": "Additional Payments (₹)",
        "recorded_refunds": "Recorded Refunds (₹)",
    }
)


left, right = st.columns(2)

with left:

    st.subheader("Return Summary")

    render_table_cards(
            returns_display,
            key="10_Reports_table_7",
        )

    show_csv_download(
        returns_display,
        "returns_summary.csv",
    )


with right:

    st.subheader("Exchange Summary")

    render_table_cards(
            exchanges_display,
            key="10_Reports_table_8",
        )

    show_csv_download(
        exchanges_display,
        "exchanges_summary.csv",
    )


# ---------------------------------------------------------
# FINANCIAL PERFORMANCE AND COSTING CONFIDENCE
# ---------------------------------------------------------

st.divider()
st.header("Financial Performance")

if financial_performance.empty:
    st.warning("Financial performance data is unavailable for this period.")
else:
    financial_row = financial_performance.iloc[0]

    def financial_value(column, default=0):
        value = financial_row.get(column, default)
        return default if value is None or pd.isna(value) else value

    net_revenue = financial_value("net_revenue", 0)
    operating_expenses = financial_value("operating_expenses", 0)
    confidence = str(financial_value("costing_confidence", "incomplete"))
    unknown_cost_components = int(
        financial_value("unknown_cost_components", 0)
    )
    estimated_cost_components = int(
        financial_value("estimated_cost_components", 0)
    )

    first, second, third = st.columns(3)
    first.metric("Net Revenue", money(net_revenue))
    second.metric("Operating Expenses", money(operating_expenses))
    third.metric("Costing Confidence", confidence.title())

    if confidence == "incomplete":
        partial_cogs = financial_value("known_net_cogs", 0)
        st.metric("Known Net COGS (partial only)", money(partial_cogs))
        st.warning(
            f"Gross profit and operating profit are unavailable because "
            f"{unknown_cost_components} transaction cost component(s) "
            "have no reliable cost snapshot. These are typically historical "
            "sales, returns or exchanges recorded before costing was enabled. "
            "VYNTORA will not invent those costs."
        )
    else:
        second_row, third_row = st.columns(2)
        second_row.metric("Net Cost of Goods Sold", money(financial_value("net_cogs", 0)))
        third_row.metric("Gross Profit", money(financial_value("gross_profit", 0)))
        st.metric("Operating Profit", money(financial_value("operating_profit", 0)))

        if confidence == "estimated":
            st.info(
                f"Profit figures include {estimated_cost_components} cost "
                "component(s) based on estimated opening inventory cost. "
                "Treat them as estimates, not fully invoice-backed figures."
            )
        else:
            st.success("All cost components in this reporting period have tracked cost snapshots.")

    financial_export = financial_performance.copy()
    show_csv_download(
        financial_export,
        "financial_performance.csv",
        label="Download Financial Performance CSV",
    )


# ---------------------------------------------------------
# END
# ---------------------------------------------------------

st.divider()

st.caption(
    "Reports are operational summaries, not a full general ledger or "
    "statutory accounting system. Recorded refunds and exchange "
    "differences do not confirm that money was actually transferred. "
    "Profit figures are shown only when cost snapshots are complete; "
    "estimated opening costs are labelled as estimates."
)
