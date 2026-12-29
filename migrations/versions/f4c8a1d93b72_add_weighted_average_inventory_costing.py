"""Add weighted-average inventory costing and immutable transaction cost snapshots.

Revision ID: f4c8a1d93b72
Revises: d2f6a19c8b42
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4c8a1d93b72"
down_revision: Union[str, Sequence[str], None] = "d2f6a19c8b42"
branch_labels = None
depends_on = None

EXPECTED_DATABASE = "garment_store"
EXPECTED_ROLE = "neondb_owner"
EXPECTED_HOST = (
    "ep-dawn-wildflower-b3nd9e8u-pooler."
    "c-4.ap-southeast-1.aws.neon.tech"
)


def _assert_migration_database():
    connection = op.get_bind()
    identity = connection.execute(sa.text(
        "SELECT current_user AS role, current_database() AS database"
    )).one()
    if identity.role != EXPECTED_ROLE:
        raise RuntimeError("Migration must run using neondb_owner.")
    if identity.database != EXPECTED_DATABASE:
        raise RuntimeError("Unexpected migration database.")
    if connection.engine.url.host != EXPECTED_HOST:
        raise RuntimeError("Migration stopped: unexpected Neon endpoint.")
    return connection


def _add_status_column(table, name):
    op.add_column(
        table,
        sa.Column(
            name,
            sa.String(length=20),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.create_check_constraint(
        f"ck_{table}_{name}_valid",
        table,
        f"{name} IN ('tracked', 'estimated', 'unknown')",
    )


def upgrade() -> None:
    connection = _assert_migration_database()
    inspector = sa.inspect(connection)

    required_tables = {
        "product_variants", "purchase_items", "sale_items",
        "sales_return_items", "exchange_items",
    }
    existing_tables = set(inspector.get_table_names(schema="public"))
    missing = required_tables - existing_tables
    if missing:
        raise RuntimeError(
            "Financial costing migration stopped; missing tables: "
            + ", ".join(sorted(missing))
        )

    existing_variant_columns = {
        column["name"] for column in inspector.get_columns("product_variants")
    }
    if "average_cost" in existing_variant_columns or "average_cost_status" in existing_variant_columns:
        raise RuntimeError(
            "Weighted-average cost columns already exist. Inspect schema before retrying."
        )

    # Variant-level weighted-average inventory cost. Existing current purchase
    # prices are retained only as an explicitly marked estimate; no historical
    # purchase ledger is reconstructed by this migration.
    op.add_column(
        "product_variants",
        sa.Column("average_cost", sa.Numeric(14, 4), nullable=True),
    )
    op.add_column(
        "product_variants",
        sa.Column(
            "average_cost_status",
            sa.String(20),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.execute(sa.text("""
        UPDATE public.product_variants
        SET average_cost = purchase_price,
            average_cost_status = 'estimated'
    """))
    op.create_check_constraint(
        "ck_product_variants_average_cost_nonnegative",
        "product_variants",
        "average_cost IS NULL OR average_cost >= 0",
    )
    op.create_check_constraint(
        "ck_product_variants_average_cost_status_valid",
        "product_variants",
        "average_cost_status IN ('tracked', 'estimated', 'unknown')",
    )

    # Keep a before/after cost audit on every future purchase line.
    op.add_column("purchase_items", sa.Column("average_cost_before", sa.Numeric(14, 4), nullable=True))
    op.add_column("purchase_items", sa.Column("average_cost_after", sa.Numeric(14, 4), nullable=True))
    _add_status_column("purchase_items", "costing_status_before")
    _add_status_column("purchase_items", "costing_status_after")

    # Immutable sale-time COGS snapshots. Existing historical sale rows stay
    # NULL/unknown because their true sale-time cost cannot be inferred safely.
    op.add_column("sale_items", sa.Column("unit_cost_snapshot", sa.Numeric(14, 4), nullable=True))
    op.add_column("sale_items", sa.Column("cogs_amount", sa.Numeric(14, 2), nullable=True))
    _add_status_column("sale_items", "costing_status")

    # Return COGS reversal is populated only when the returned item is restocked.
    op.add_column("sales_return_items", sa.Column("unit_cost_snapshot", sa.Numeric(14, 4), nullable=True))
    op.add_column("sales_return_items", sa.Column("cogs_reversal_amount", sa.Numeric(14, 2), nullable=True))
    _add_status_column("sales_return_items", "costing_status")

    # Exchange accounting reverses the original item's COGS and adds the
    # replacement item's COGS. Legacy exchange rows remain unknown/NULL.
    op.add_column("exchange_items", sa.Column("original_unit_cost_snapshot", sa.Numeric(14, 4), nullable=True))
    op.add_column("exchange_items", sa.Column("replacement_unit_cost_snapshot", sa.Numeric(14, 4), nullable=True))
    op.add_column("exchange_items", sa.Column("original_cogs_reversal_amount", sa.Numeric(14, 2), nullable=True))
    op.add_column("exchange_items", sa.Column("replacement_cogs_amount", sa.Numeric(14, 2), nullable=True))
    _add_status_column("exchange_items", "original_costing_status")
    _add_status_column("exchange_items", "replacement_costing_status")


def downgrade() -> None:
    connection = _assert_migration_database()
    has_post_migration_cost_data = connection.execute(sa.text("""
        SELECT
            EXISTS (SELECT 1 FROM public.purchase_items
                    WHERE average_cost_before IS NOT NULL OR average_cost_after IS NOT NULL)
            OR EXISTS (SELECT 1 FROM public.sale_items
                       WHERE unit_cost_snapshot IS NOT NULL OR cogs_amount IS NOT NULL)
            OR EXISTS (SELECT 1 FROM public.sales_return_items
                       WHERE unit_cost_snapshot IS NOT NULL OR cogs_reversal_amount IS NOT NULL)
            OR EXISTS (SELECT 1 FROM public.exchange_items
                       WHERE original_unit_cost_snapshot IS NOT NULL
                          OR replacement_unit_cost_snapshot IS NOT NULL
                          OR original_cogs_reversal_amount IS NOT NULL
                          OR replacement_cogs_amount IS NOT NULL)
            OR EXISTS (SELECT 1 FROM public.product_variants WHERE average_cost_status = 'tracked')
    """)).scalar_one()
    if has_post_migration_cost_data:
        raise RuntimeError(
            "Downgrade refused: weighted-average cost snapshots or tracked costs exist. "
            "Export/reconcile this financial data before downgrading."
        )

    for table, column in [
        ("exchange_items", "replacement_costing_status"),
        ("exchange_items", "original_costing_status"),
        ("sales_return_items", "costing_status"),
        ("sale_items", "costing_status"),
        ("purchase_items", "costing_status_after"),
        ("purchase_items", "costing_status_before"),
    ]:
        op.drop_constraint(f"ck_{table}_{column}_valid", table, type_="check")
        op.drop_column(table, column)

    for table, column in [
        ("exchange_items", "replacement_cogs_amount"),
        ("exchange_items", "original_cogs_reversal_amount"),
        ("exchange_items", "replacement_unit_cost_snapshot"),
        ("exchange_items", "original_unit_cost_snapshot"),
        ("sales_return_items", "cogs_reversal_amount"),
        ("sales_return_items", "unit_cost_snapshot"),
        ("sale_items", "cogs_amount"),
        ("sale_items", "unit_cost_snapshot"),
        ("purchase_items", "average_cost_after"),
        ("purchase_items", "average_cost_before"),
    ]:
        op.drop_column(table, column)

    op.drop_constraint("ck_product_variants_average_cost_status_valid", "product_variants", type_="check")
    op.drop_constraint("ck_product_variants_average_cost_nonnegative", "product_variants", type_="check")
    op.drop_column("product_variants", "average_cost_status")
    op.drop_column("product_variants", "average_cost")
