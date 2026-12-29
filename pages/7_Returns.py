from decimal import Decimal, InvalidOperation

import pandas as pd
import streamlit as st

from ui.cards import render_table_cards


from ui.mobile import inject_mobile_styles
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError

from database.tenant import business_session

from database.models import (
    Sale,
    SaleItem,
    Product,
    ProductVariant,
    SalesReturn,
    SalesReturnItem,
    Exchange,
    ExchangeItem,
)

from services.returns import process_return
from services.transaction_eligibility import get_remaining_quantity
from services.discount_pricing import calculate_sale_item_slice

from services.page_guard import require_page_context
from services.catalog import format_variant_attributes


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Returns | VYNTORA",
    page_icon="↩️",
    layout="wide",
)

inject_mobile_styles()


# ============================================================
# AUTHENTICATION AND BUSINESS CONTEXT
# ============================================================

context = require_page_context()

user = context.user
business = context.business
role = context.role

BUSINESS_ID = business.id

CAN_MANAGE_RETURNS = role in ("owner", "manager")


# ============================================================
# PAGE HEADER
# ============================================================

st.title("↩️ Returns")

st.caption(
    f"Business: {business.name} | "
    f"Account: {user.email} | "
    f"Role: {role.title()}"
)

st.write(
    "Process customer returns, record refunds, and update inventory."
)

if not CAN_MANAGE_RETURNS:
    st.info(
        "You have read-only access to return records. "
        "Contact your business owner or manager to process returns."
    )

st.divider()


# Display the result of the most recently processed return.

last_return_number = st.session_state.pop(
    "last_return_number",
    None,
)

if last_return_number:
    st.success(
        f"Return processed successfully! "
        f"Return number: {last_return_number}"
    )


# ============================================================
# LOAD BUSINESS SALES
# ============================================================

def load_sales(business_id):

    with business_session(business_id) as session:

        sales = session.execute(
            select(Sale)
            .where(
                Sale.business_id == business_id
            )
            .order_by(
                Sale.sale_date.desc(),
                Sale.id.desc(),
            )
        ).scalars().all()

        return [
            {
                "id": sale.id,
                "invoice_number": sale.invoice_number,
                "date": sale.sale_date,
                "customer_name": (
                    sale.customer_name or "Walk-in Customer"
                ),
                "customer_phone": (
                    sale.customer_phone or "-"
                ),
            }
            for sale in sales
        ]


# ============================================================
# LOAD RETURNABLE ITEMS
# ============================================================

def load_returnable_items(business_id, sale_id):
    """
    Load original sale items and calculate their remaining
    returnable quantities.

    Remaining quantity accounts for:

        Sold quantity
        - Previously returned quantity
        - Previously exchanged quantity

    Discount information is also loaded for accurate refund
    calculations.
    """

    with business_session(business_id) as session:

        # ----------------------------------------------------
        # CONFIRM SALE OWNERSHIP
        # ----------------------------------------------------

        sale = session.execute(
            select(Sale)
            .where(
                Sale.id == sale_id,
                Sale.business_id == business_id,
            )
        ).scalar_one_or_none()

        if sale is None:
            raise ValueError(
                "Original sale not found in your business."
            )

        # ----------------------------------------------------
        # LOAD ORIGINAL SALE ITEMS
        # ----------------------------------------------------

        rows = session.execute(
            select(
                SaleItem,
                ProductVariant,
                Product,
            )
            .join(
                ProductVariant,
                (
                    ProductVariant.id == SaleItem.variant_id
                )
                & (
                    ProductVariant.business_id
                    == SaleItem.business_id
                ),
            )
            .join(
                Product,
                (
                    Product.id == ProductVariant.product_id
                )
                & (
                    Product.business_id
                    == ProductVariant.business_id
                ),
            )
            .where(
                SaleItem.sale_id == sale_id,
                SaleItem.business_id == business_id,
                ProductVariant.business_id == business_id,
                Product.business_id == business_id,
            )
            .order_by(
                SaleItem.id
            )
        ).all()

        result = []

        # ----------------------------------------------------
        # PROCESS EACH SALE ITEM
        # ----------------------------------------------------

        for item, variant, product in rows:

            sold_quantity = int(item.quantity)

            # ------------------------------------------------
            # PREVIOUSLY RETURNED QUANTITY
            # ------------------------------------------------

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
                        SalesReturn.id
                        == SalesReturnItem.return_id
                    )
                    & (
                        SalesReturn.business_id
                        == SalesReturnItem.business_id
                    ),
                )
                .where(
                    SalesReturn.sale_id == sale_id,
                    SalesReturn.business_id == business_id,
                    SalesReturnItem.sale_item_id == item.id,
                    SalesReturnItem.business_id == business_id,
                )
            ).scalar_one()

            returned_quantity = int(
                returned_quantity or 0
            )

            # ------------------------------------------------
            # PREVIOUSLY EXCHANGED QUANTITY
            # ------------------------------------------------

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
                        Exchange.id == ExchangeItem.exchange_id
                    )
                    & (
                        Exchange.business_id
                        == ExchangeItem.business_id
                    ),
                )
                .where(
                    Exchange.sale_id == sale_id,
                    Exchange.business_id == business_id,
                    ExchangeItem.original_sale_item_id == item.id,
                    ExchangeItem.business_id == business_id,
                )
            ).scalar_one()

            exchanged_quantity = int(
                exchanged_quantity or 0
            )

            # ------------------------------------------------
            # CALCULATE REMAINING ELIGIBLE QUANTITY
            # ------------------------------------------------

            remaining = get_remaining_quantity(
                session=session,
                business_id=business_id,
                sale_id=sale_id,
                sale_item_id=item.id,
                sold_quantity=sold_quantity,
            )

            remaining = int(remaining)

            if remaining < 0 or remaining > sold_quantity:
                raise ValueError(
                    f"Invalid remaining quantity for sale item {item.id}."
                )

            consumed_quantity = (
                sold_quantity - remaining
            )

            # Verify that the shared eligibility calculation
            # agrees with the individual return and exchange totals.

            recorded_consumption = (
                returned_quantity + exchanged_quantity
            )

            if consumed_quantity != recorded_consumption:
                raise ValueError(
                    "Return and exchange quantities do not reconcile "
                    f"for sale item {item.id}. "
                    "Review the transaction records before processing "
                    "another return."
                )

            # ------------------------------------------------
            # LOAD ORIGINAL PRICING INFORMATION
            # ------------------------------------------------

            selling_price = Decimal(
                str(item.selling_price)
            )

            line_subtotal = Decimal(
                str(item.subtotal)
            )

            line_discount = Decimal(
                str(item.discount_amount)
            )

            net_sale_value = (
                line_subtotal - line_discount
            )

            if net_sale_value < Decimal("0.00"):
                raise ValueError(
                    f"Invalid discount allocation for sale item {item.id}."
                )

            # ------------------------------------------------
            # ADD ITEM TO RESULT
            # ------------------------------------------------

            result.append(
                {
                    "sale_item_id": item.id,
                    "variant_id": variant.id,

                    "product": product.name,
                    "sku": variant.sku,
                    "size": variant.size or "-",
                    "color": variant.color or "-",
                    "attributes": dict(variant.attributes or {}),
                    "unit_of_measure": variant.unit_of_measure,

                    "sold_quantity": sold_quantity,
                    "returned_quantity": returned_quantity,
                    "exchanged_quantity": exchanged_quantity,
                    "consumed_quantity": consumed_quantity,
                    "remaining": remaining,

                    "price": selling_price,
                    "subtotal": line_subtotal,
                    "discount_amount": line_discount,
                    "net_sale_value": net_sale_value,
                }
            )

        return result


# ============================================================
# LOAD RETURN HISTORY
# ============================================================

def load_return_history(business_id):

    with business_session(business_id) as session:

        rows = session.execute(
            select(
                SalesReturn,
                Sale,
            )
            .join(
                Sale,
                (
                    Sale.id == SalesReturn.sale_id
                )
                & (
                    Sale.business_id
                    == SalesReturn.business_id
                ),
            )
            .where(
                SalesReturn.business_id == business_id,
                Sale.business_id == business_id,
            )
            .order_by(
                SalesReturn.return_date.desc(),
                SalesReturn.id.desc(),
            )
        ).all()

        return [
            {
                "Return Number": record.return_number,

                "Original Invoice": sale.invoice_number,

                "Date": (
                    record.return_date.strftime(
                        "%d-%m-%Y %H:%M"
                    )
                    if record.return_date
                    else ""
                ),

                "Customer": (
                    record.customer_name or "Walk-in Customer"
                ),

                "Refund (₹)": float(
                    record.refund_amount or 0
                ),

                "Reason": record.reason or "-",

                "Notes": record.notes or "",
            }
            for record, sale in rows
        ]


# ============================================================
# LOAD PAGE DATA
# ============================================================

try:

    sales = load_sales(BUSINESS_ID)

    history = load_return_history(BUSINESS_ID)

except SQLAlchemyError as error:

    st.error(
        "Could not load sales or return information."
    )

    with st.expander("Technical details"):
        st.code(str(error))

    st.stop()


# ============================================================
# TABS
# ============================================================

if CAN_MANAGE_RETURNS:

    tab_new, tab_history = st.tabs(
        [
            "➕ Process Return",
            "📋 Return History",
        ]
    )

else:

    tab_history = st.container()


# ============================================================
# PROCESS RETURN
# ============================================================

if CAN_MANAGE_RETURNS:

    with tab_new:

        st.subheader("Process Customer Return")

        if not sales:

            st.info(
                "No sales found. Complete a sale before recording a return."
            )

        else:

            # ------------------------------------------------
            # SELECT ORIGINAL SALE
            # ------------------------------------------------

            sale_by_id = {
                sale["id"]: sale
                for sale in sales
            }

            sale_ids = list(sale_by_id)

            selected_sale_id = st.selectbox(
                "Select the original sales invoice",

                options=sale_ids,

                format_func=lambda sale_id: (
                    f"{sale_by_id[sale_id]['invoice_number']} | "
                    f"{sale_by_id[sale_id]['customer_name']} | "
                    f"{sale_by_id[sale_id]['date'].strftime('%d-%m-%Y %H:%M')}"
                ),

                key="return_selected_sale",
            )

            selected_sale = sale_by_id[selected_sale_id]

            st.write(
                f"**Customer:** {selected_sale['customer_name']}"
            )

            st.write(
                f"**Phone:** {selected_sale['customer_phone']}"
            )

            # ------------------------------------------------
            # LOAD ITEMS FOR SELECTED SALE
            # ------------------------------------------------

            try:

                items = load_returnable_items(
                    BUSINESS_ID,
                    selected_sale_id,
                )

            except (SQLAlchemyError, ValueError) as error:

                st.error(
                    f"Could not load returnable items: {error}"
                )

                st.stop()

            if not items:

                st.warning(
                    "No items were found for this sale."
                )

            else:

                # ------------------------------------------------
                # DISPLAY SALE ITEMS
                # ------------------------------------------------

                display_items = []

                for item in items:

                    display_items.append(
                        {
                            "Sale Item ID": item["sale_item_id"],

                            "Product": item["product"],

                            "SKU": item["sku"],

                            "Size": item["size"],

                            "Color": item["color"],
                            "Other Attributes": format_variant_attributes(
                                item.get("attributes"),
                                item.get("size"),
                                item.get("color"),
                                item.get("unit_of_measure"),
                            ),

                            "Sold": item["sold_quantity"],

                            "Previously Returned": (
                                item["returned_quantity"]
                            ),

                            "Previously Exchanged": (
                                item["exchanged_quantity"]
                            ),

                            "Eligible to Return": (
                                item["remaining"]
                            ),

                            "Gross Subtotal (₹)": float(
                                item["subtotal"]
                            ),

                            "Allocated Discount (₹)": float(
                                item["discount_amount"]
                            ),

                            "Net Sale Value (₹)": float(
                                item["net_sale_value"]
                            ),
                        }
                    )

                render_table_cards(
            pd.DataFrame(display_items),
            key="7_Returns_table_1",
        )

                # ------------------------------------------------
                # FILTER ELIGIBLE ITEMS
                # ------------------------------------------------

                eligible_items = [
                    item
                    for item in items
                    if item["remaining"] > 0
                ]

                if not eligible_items:

                    st.warning(
                        "All items in this sale have already been "
                        "returned or exchanged."
                    )

                else:

                    st.markdown("### Return Details")

                    eligible_ids = [
                        item["sale_item_id"]
                        for item in eligible_items
                    ]

                    item_by_id = {
                        item["sale_item_id"]: item
                        for item in eligible_items
                    }

                    # ------------------------------------------------
                    # SELECT ITEM
                    # ------------------------------------------------

                    selected_item_id = st.selectbox(
                        "Product being returned",

                        options=eligible_ids,

                        format_func=lambda item_id: (
                            f"{item_by_id[item_id]['product']} | "
                            f"Size: {item_by_id[item_id]['size']} | "
                            f"Color: {item_by_id[item_id]['color']} | "
                            f"SKU: {item_by_id[item_id]['sku']} | "
                            f"Remaining: {item_by_id[item_id]['remaining']}"
                        ),

                        key=f"return_item_{selected_sale_id}",
                    )

                    chosen_item = item_by_id[selected_item_id]

                    # ------------------------------------------------
                    # RETURN QUANTITY
                    # ------------------------------------------------

                    return_quantity = st.number_input(
                        "Quantity being returned",

                        min_value=1,

                        max_value=int(
                            chosen_item["remaining"]
                        ),

                        value=1,

                        step=1,

                        key=(
                            f"return_quantity_"
                            f"{selected_sale_id}_"
                            f"{selected_item_id}_"
                            f"{chosen_item['remaining']}"
                        ),
                    )

                    return_quantity = int(return_quantity)

                    # ------------------------------------------------
                    # CALCULATE DISCOUNTED REFUND VALUE
                    # ------------------------------------------------

                    try:

                        refund_calculation = calculate_sale_item_slice(
                            sold_quantity=chosen_item["sold_quantity"],

                            selling_price=chosen_item["price"],

                            line_subtotal=chosen_item["subtotal"],

                            line_discount=chosen_item["discount_amount"],

                            consumed_before=chosen_item["consumed_quantity"],

                            quantity=return_quantity,
                        )

                        maximum_refund = Decimal(
                            str(refund_calculation["net_amount"])
                        ).quantize(
                            Decimal("0.01")
                        )

                        returned_discount = Decimal(
                            str(refund_calculation["discount_amount"])
                        ).quantize(
                            Decimal("0.01")
                        )

                        returned_gross_value = Decimal(
                            str(refund_calculation["gross_amount"])
                        ).quantize(
                            Decimal("0.01")
                        )

                    except (ValueError, TypeError, InvalidOperation) as error:

                        st.error(
                            f"Could not calculate the refund amount: {error}"
                        )

                        st.stop()

                    # ------------------------------------------------
                    # SHOW REFUND BREAKDOWN
                    # ------------------------------------------------

                    st.markdown("#### Refund Calculation")

                    col1, col2, col3 = st.columns(3)

                    with col1:

                        st.metric(
                            "Gross Value",
                            f"₹{returned_gross_value:.2f}",
                        )

                    with col2:

                        st.metric(
                            "Allocated Discount",
                            f"₹{returned_discount:.2f}",
                        )

                    with col3:

                        st.metric(
                            "Maximum Refund",
                            f"₹{maximum_refund:.2f}",
                        )

                    st.caption(
                        "The maximum refund includes the original sale discount "
                        "allocated to these returned units. Previously returned "
                        "and exchanged units are excluded from this calculation."
                    )

                    # ------------------------------------------------
                    # RETURN FORM
                    # ------------------------------------------------

                    with st.form("return_form"):

                        refund_amount = st.number_input(
                            "Refund Amount (₹)",

                            min_value=0.0,

                            max_value=float(maximum_refund),

                            value=float(maximum_refund),

                            step=0.01,

                            format="%.2f",

                            key=(
                                f"return_refund_"
                                f"{selected_sale_id}_"
                                f"{selected_item_id}_"
                                f"{return_quantity}_"
                                f"{maximum_refund}"
                            ),
                        )

                        reason = st.selectbox(
                            "Reason for return",

                            [
                                "Size issue",
                                "Color issue",
                                "Defective product",
                                "Customer changed mind",
                                "Wrong item",
                                "Other",
                            ],
                        )

                        notes = st.text_area(
                            "Additional Notes (optional)"
                        )

                        restock = st.checkbox(
                            "Add returned item(s) back to inventory",
                            value=True,
                        )

                        st.caption(
                            "The refund amount is recorded for bookkeeping. "
                            "This page does not initiate an actual payment refund."
                        )

                        submitted = st.form_submit_button(
                            "Process Return",

                            type="primary",

                            width="stretch",
                        )

                        # ------------------------------------------------
                        # SUBMIT RETURN
                        # ------------------------------------------------

                        if submitted:

                            try:

                                parsed_refund = Decimal(
                                    str(refund_amount)
                                ).quantize(
                                    Decimal("0.01")
                                )

                                if (
                                    not parsed_refund.is_finite()
                                    or parsed_refund < Decimal("0.00")
                                ):

                                    st.error(
                                        "Enter a valid refund amount."
                                    )

                                elif parsed_refund > maximum_refund:

                                    st.error(
                                        "The refund cannot exceed the "
                                        f"maximum eligible amount of "
                                        f"₹{maximum_refund:.2f}."
                                    )

                                else:

                                    result = process_return(
                                        business_id=BUSINESS_ID,

                                        sale_id=selected_sale_id,

                                        items=[
                                            {
                                                "sale_item_id": selected_item_id,

                                                "quantity": return_quantity,

                                                "refund_amount": str(
                                                    parsed_refund
                                                ),
                                            }
                                        ],

                                        reason=reason,

                                        notes=notes,

                                        restock=restock,
                                    )

                                    if result.get("success"):

                                        st.session_state[
                                            "last_return_number"
                                        ] = result["return_number"]

                                        st.rerun()

                                    else:

                                        st.error(
                                            result.get(
                                                "error",
                                                "Could not process the return.",
                                            )
                                        )

                            except (
                                InvalidOperation,
                                ValueError,
                                TypeError,
                            ) as error:

                                st.error(
                                    f"Invalid return information: {error}"
                                )

                            except SQLAlchemyError as error:

                                st.error(
                                    "A database error occurred while "
                                    "processing the return."
                                )

                                with st.expander("Technical details"):
                                    st.code(str(error))


# ============================================================
# RETURN HISTORY
# ============================================================

with tab_history:

    st.subheader("Return History")

    if not history:

        st.info(
            "No returns have been recorded yet."
        )

    else:

        history_df = pd.DataFrame(history)

        render_table_cards(
            history_df,
            key="7_Returns_table_2",
        )

        st.download_button(
            "Download Return History (CSV)",

            data=history_df.to_csv(
                index=False
            ).encode("utf-8-sig"),

            file_name="returns_history.csv",

            mime="text/csv",
        )