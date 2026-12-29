"""Add original discount amount to exchange items.

Revision ID: bef0cfcb8695
Revises: a9d4c73e2b61
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "bef0cfcb8695"
down_revision: Union[str, Sequence[str], None] = "a9d4c73e2b61"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


EXPECTED_DATABASE = "garment_store"
EXPECTED_ROLE = "neondb_owner"

EXPECTED_HOST = (
    "ep-dawn-wildflower-b3nd9e8u-pooler."
    "c-4.ap-southeast-1.aws.neon.tech"
)


# ============================================================
# DATABASE IDENTITY VALIDATION
# ============================================================

def assert_migration_database():

    connection = op.get_bind()

    identity = connection.execute(
        sa.text("""
            SELECT
                current_user AS role,
                current_database() AS database
        """)
    ).one()

    actual_host = connection.engine.url.host

    if identity.role != EXPECTED_ROLE:
        raise RuntimeError(
            "Migration must run using neondb_owner."
        )

    if identity.database != EXPECTED_DATABASE:
        raise RuntimeError(
            "Unexpected migration database."
        )

    if actual_host != EXPECTED_HOST:
        raise RuntimeError(
            "Migration stopped: unexpected Neon endpoint. "
            "Expected the VYNTORA migration-test endpoint."
        )

    return connection


# ============================================================
# UPGRADE
# ============================================================

def upgrade() -> None:

    connection = assert_migration_database()

    # --------------------------------------------------------
    # 1. VERIFY TABLE AND COLUMN STATE
    # --------------------------------------------------------

    inspector = sa.inspect(connection)

    if not inspector.has_table(
        "exchange_items",
        schema="public",
    ):
        raise RuntimeError(
            "The exchange_items table does not exist."
        )

    existing_columns = {
        column["name"]
        for column in inspector.get_columns(
            "exchange_items",
            schema="public",
        )
    }

    if "original_discount_amount" in existing_columns:
        raise RuntimeError(
            "original_discount_amount already exists. "
            "Manual database inspection is required."
        )

    required_columns = {
        "business_id",
        "exchange_id",
        "original_sale_item_id",
        "quantity",
        "original_unit_price",
    }

    if not required_columns.issubset(existing_columns):
        raise RuntimeError(
            "The exchange_items table does not have "
            "all expected columns."
        )

        # --------------------------------------------------------
        # 2. CHECK HISTORICAL DISCOUNTED EXCHANGES
        # --------------------------------------------------------

        business_ids = connection.execute(
            sa.text("""
                SELECT id
                FROM public.businesses
                ORDER BY id
            """)
        ).scalars().all()

        discounted_exchanges = 0

        for business_id in business_ids:

            # Establish tenant context because both tables
            # have forced Row-Level Security.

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

            count = connection.execute(
                sa.text("""
                    SELECT COUNT(*)
                    FROM public.exchange_items AS ei
                    JOIN public.sale_items AS si
                    ON si.id = ei.original_sale_item_id
                    AND si.business_id = ei.business_id
                    WHERE ei.business_id = :business_id
                    AND si.discount_amount > 0
                """),
                {
                    "business_id": business_id
                },
            ).scalar_one()

            discounted_exchanges += count

        if discounted_exchanges:
            raise RuntimeError(
                f"Found {discounted_exchanges} exchange item(s) "
                "linked to discounted sale items. "
                "Historical discount allocation must be reviewed "
                "before applying this migration."
            )

    # --------------------------------------------------------
    # 3. ADD DISCOUNT COLUMN
    # --------------------------------------------------------

    op.add_column(
        "exchange_items",
        sa.Column(
            "original_discount_amount",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        schema="public",
    )

    # --------------------------------------------------------
    # 4. ADD NON-NEGATIVE CONSTRAINT
    # --------------------------------------------------------

    op.create_check_constraint(
        "ck_exchange_items_original_discount_nonnegative",
        "exchange_items",
        "original_discount_amount >= 0",
        schema="public",
    )

    # --------------------------------------------------------
    # 5. ENSURE DISCOUNT DOES NOT EXCEED EXCHANGED VALUE
    # --------------------------------------------------------

    op.create_check_constraint(
        "ck_exchange_items_original_discount_lte_value",
        "exchange_items",
        (
            "original_discount_amount "
            "<= original_unit_price * quantity"
        ),
        schema="public",
    )

    # --------------------------------------------------------
    # 6. VERIFY MIGRATION RESULT
    # --------------------------------------------------------

    result = connection.execute(
        sa.text("""
            SELECT
                COUNT(*) AS total_exchange_items,
                COUNT(*) FILTER (
                    WHERE original_discount_amount = 0
                ) AS zero_discount_items,
                COUNT(*) FILTER (
                    WHERE original_discount_amount IS NULL
                ) AS null_discount_items
            FROM public.exchange_items
        """)
    ).one()

    if result.null_discount_items:
        raise RuntimeError(
            "Exchange discount migration produced NULL values."
        )

    print(
        "Exchange discount migration completed: "
        f"{result.total_exchange_items} existing exchange items, "
        f"{result.zero_discount_items} with zero discount."
    )


# ============================================================
# DOWNGRADE
# ============================================================

def downgrade() -> None:

    assert_migration_database()

    # --------------------------------------------------------
    # 1. REMOVE CHECK CONSTRAINTS
    # --------------------------------------------------------

    op.drop_constraint(
        "ck_exchange_items_original_discount_lte_value",
        "exchange_items",
        type_="check",
        schema="public",
    )

    op.drop_constraint(
        "ck_exchange_items_original_discount_nonnegative",
        "exchange_items",
        type_="check",
        schema="public",
    )

    # --------------------------------------------------------
    # 2. REMOVE DISCOUNT COLUMN
    # --------------------------------------------------------

    op.drop_column(
        "exchange_items",
        "original_discount_amount",
        schema="public",
    )