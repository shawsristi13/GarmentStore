"""Add sale item discount allocation.

Revision ID: a9d4c73e2b61
Revises: 59f790462825
"""

from decimal import Decimal
from alembic import op
import sqlalchemy as sa


revision = "a9d4c73e2b61"
down_revision = "59f790462825"
branch_labels = None
depends_on = None


CENT = Decimal("0.01")


# ============================================================
# FINANCIAL VALIDATION
# ============================================================

def to_cents(value, field_name):
    """
    Convert a monetary database value into integer paise.

    Floating-point arithmetic is deliberately avoided.
    """

    amount = Decimal(str(value))

    if not amount.is_finite() or amount < 0:
        raise RuntimeError(
            f"Invalid historical financial value: {field_name}"
        )

    rounded = amount.quantize(CENT)

    if amount != rounded:
        raise RuntimeError(
            f"Unexpected fractional paise in {field_name}."
        )

    return int(rounded * 100)


# ============================================================
# PROPORTIONAL DISCOUNT ALLOCATION
# ============================================================

def allocate_discount(
    item_rows,
    subtotal_cents,
    discount_cents,
):
    """
    Allocate a sale-level discount proportionally across
    its sale items.

    Uses the largest remainder method.

    All calculations use integer paise.

    The resulting allocations always sum exactly to the
    original sale discount.
    """

    if subtotal_cents < 0 or discount_cents < 0:
        raise RuntimeError(
            "Negative sale subtotal or discount."
        )

    if discount_cents > subtotal_cents:
        raise RuntimeError(
            "Sale discount exceeds sale subtotal."
        )

    for item_id, line_cents in item_rows:

        if line_cents < 0:
            raise RuntimeError(
                f"Negative subtotal for sale item {item_id}."
            )

    if sum(line_cents for _, line_cents in item_rows) != subtotal_cents:
        raise RuntimeError(
            "Sale item subtotals do not equal the sale subtotal."
        )

    if subtotal_cents == 0:

        if discount_cents != 0:
            raise RuntimeError(
                "A zero-subtotal sale cannot contain a discount."
            )

        return {
            item_id: 0
            for item_id, _ in item_rows
        }

    allocated = {}
    remainders = []

    for item_id, line_cents in item_rows:

        numerator = discount_cents * line_cents

        base_allocation, remainder = divmod(
            numerator,
            subtotal_cents,
        )

        allocated[item_id] = base_allocation

        remainders.append(
            (item_id, line_cents, remainder)
        )

    remaining_cents = (
        discount_cents - sum(allocated.values())
    )

    # Deterministic tie-breaking by sale item ID.
    remainders.sort(
        key=lambda row: (-row[2], row[0])
    )

    if not 0 <= remaining_cents <= len(remainders):
        raise RuntimeError(
            "Discount allocation could not be reconciled."
        )

    for item_id, line_cents, remainder in (
        remainders[:remaining_cents]
    ):
        allocated[item_id] += 1

    for item_id, line_cents in item_rows:

        if allocated[item_id] > line_cents:
            raise RuntimeError(
                f"Discount exceeds subtotal for sale item {item_id}."
            )

    if sum(allocated.values()) != discount_cents:
        raise RuntimeError(
            "Allocated discounts do not equal the original discount."
        )

    return allocated


# ============================================================
# UPGRADE
# ============================================================

def upgrade():

    connection = op.get_bind()

    # --------------------------------------------------------
    # 1. VERIFY DATABASE IDENTITY
    # --------------------------------------------------------

    identity = connection.execute(
        sa.text("""
            SELECT
                current_user,
                current_database()
        """)
    ).one()

    if identity.current_user != "neondb_owner":
        raise RuntimeError(
            "Migration must run using neondb_owner."
        )

    if identity.current_database != "garment_store":
        raise RuntimeError(
            "Unexpected migration database."
        )

    # --------------------------------------------------------
    # 2. ADD TEMPORARILY NULLABLE COLUMN
    # --------------------------------------------------------

    op.add_column(
        "sale_items",
        sa.Column(
            "discount_amount",
            sa.Numeric(12, 2),
            nullable=True,
        ),
    )

    # --------------------------------------------------------
    # 3. FETCH ALL BUSINESS IDS
    # --------------------------------------------------------

    business_ids = connection.execute(
        sa.text("""
            SELECT id
            FROM public.businesses
            ORDER BY id
        """)
    ).scalars().all()

    if not business_ids:
        raise RuntimeError(
            "No businesses found. Migration stopped."
        )

    total_sales_processed = 0
    total_items_processed = 0

    # --------------------------------------------------------
    # 4. PROCESS EACH BUSINESS UNDER ITS TENANT CONTEXT
    # --------------------------------------------------------

    for business_id in business_ids:

        # Required because sale_items and sales use forced RLS.
        connection.execute(
            sa.text("""
                SELECT set_config(
                    'app.current_business_id',
                    :business_id,
                    true
                )
            """),
            {
                "business_id": str(business_id)
            },
        )

        # ----------------------------------------------------
        # LOAD SALES
        # ----------------------------------------------------

        sales = connection.execute(
            sa.text("""
                SELECT
                    id,
                    subtotal,
                    discount,
                    total_amount
                FROM public.sales
                WHERE business_id = :business_id
                ORDER BY id
            """),
            {
                "business_id": business_id
            },
        ).fetchall()

        # ----------------------------------------------------
        # LOAD SALE ITEMS
        # ----------------------------------------------------

        sale_items = connection.execute(
            sa.text("""
                SELECT
                    id,
                    sale_id,
                    quantity,
                    selling_price,
                    subtotal
                FROM public.sale_items
                WHERE business_id = :business_id
                ORDER BY sale_id, id
            """),
            {
                "business_id": business_id
            },
        ).fetchall()

        items_by_sale = {}

        for item in sale_items:

            items_by_sale.setdefault(
                item.sale_id,
                [],
            ).append(item)

        updates = []

        # ----------------------------------------------------
        # PROCESS EACH SALE
        # ----------------------------------------------------

        for sale in sales:

            sale_subtotal = to_cents(
                sale.subtotal,
                f"Sale {sale.id} subtotal",
            )

            sale_discount = to_cents(
                sale.discount,
                f"Sale {sale.id} discount",
            )

            sale_total = to_cents(
                sale.total_amount,
                f"Sale {sale.id} total",
            )

            if sale_discount > sale_subtotal:
                raise RuntimeError(
                    f"Sale {sale.id}: discount exceeds subtotal."
                )

            if sale_total != sale_subtotal - sale_discount:
                raise RuntimeError(
                    f"Sale {sale.id}: financial totals do not reconcile."
                )

            items = items_by_sale.get(sale.id, [])

            item_rows = []

            for item in items:

                if (
                    isinstance(item.quantity, bool)
                    or not isinstance(item.quantity, int)
                    or item.quantity <= 0
                ):
                    raise RuntimeError(
                        f"Sale item {item.id}: invalid quantity."
                    )

                unit_price = to_cents(
                    item.selling_price,
                    f"Sale item {item.id} selling price",
                )

                line_subtotal = to_cents(
                    item.subtotal,
                    f"Sale item {item.id} subtotal",
                )

                if unit_price * item.quantity != line_subtotal:
                    raise RuntimeError(
                        f"Sale item {item.id}: "
                        "selling price and quantity do not match subtotal."
                    )

                item_rows.append(
                    (item.id, line_subtotal)
                )

            # ------------------------------------------------
            # VERIFY ORIGINAL FINANCIAL TOTALS
            # ------------------------------------------------

            item_total = sum(
                line_cents
                for item_id, line_cents in item_rows
            )

            if item_total != sale_subtotal:
                raise RuntimeError(
                    f"Sale {sale.id}: sale item totals do not "
                    "match the original sale subtotal."
                )

            # ------------------------------------------------
            # ALLOCATE DISCOUNT
            # ------------------------------------------------

            allocations = allocate_discount(
                item_rows=item_rows,
                subtotal_cents=sale_subtotal,
                discount_cents=sale_discount,
            )

            for item_id, discount_cents in allocations.items():

                discount_amount = (
                    Decimal(discount_cents) / Decimal(100)
                )

                updates.append({
                    "business_id": business_id,
                    "item_id": item_id,
                    "discount_amount": discount_amount,
                })

            total_sales_processed += 1
            total_items_processed += len(items)

        # ----------------------------------------------------
        # SAVE ALLOCATIONS
        # ----------------------------------------------------

        if updates:

            connection.execute(
                sa.text("""
                    UPDATE public.sale_items
                    SET discount_amount = :discount_amount
                    WHERE id = :item_id
                      AND business_id = :business_id
                """),
                updates,
            )

        # ----------------------------------------------------
        # VERIFY BUSINESS BACKFILL
        # ----------------------------------------------------

        remaining_nulls = connection.execute(
            sa.text("""
                SELECT COUNT(*)
                FROM public.sale_items
                WHERE business_id = :business_id
                  AND discount_amount IS NULL
            """),
            {
                "business_id": business_id
            },
        ).scalar_one()

        if remaining_nulls:
            raise RuntimeError(
                f"Business {business_id}: "
                f"{remaining_nulls} sale items were not backfilled."
            )

    # --------------------------------------------------------
    # 5. VERIFY GLOBAL BACKFILL
    # --------------------------------------------------------

    # The final tenant context is still active here.
    # Therefore, each tenant was already checked individually.

    # --------------------------------------------------------
    # 6. MAKE COLUMN NON-NULLABLE
    # --------------------------------------------------------

    op.alter_column(
        "sale_items",
        "discount_amount",
        existing_type=sa.Numeric(12, 2),
        nullable=False,
        server_default=sa.text("0.00"),
    )

    # --------------------------------------------------------
    # 7. ADD DATABASE CONSTRAINTS
    # --------------------------------------------------------

    op.create_check_constraint(
        "ck_sale_items_discount_nonnegative",
        "sale_items",
        "discount_amount >= 0",
    )

    op.create_check_constraint(
        "ck_sale_items_discount_lte_subtotal",
        "sale_items",
        "discount_amount <= subtotal",
    )

    print(
        "Sale item discount allocation migration completed: "
        f"{total_sales_processed} sales, "
        f"{total_items_processed} sale items."
    )


# ============================================================
# DOWNGRADE
# ============================================================

def downgrade():

    op.drop_constraint(
        "ck_sale_items_discount_lte_subtotal",
        "sale_items",
        type_="check",
    )

    op.drop_constraint(
        "ck_sale_items_discount_nonnegative",
        "sale_items",
        type_="check",
    )

    op.drop_column(
        "sale_items",
        "discount_amount",
    )