"""Generalize product variants with flexible attributes and units.

Revision ID: d2f6a19c8b42
Revises: bef0cfcb8695
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d2f6a19c8b42"
down_revision: Union[str, Sequence[str], None] = "bef0cfcb8695"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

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


def upgrade() -> None:
    connection = _assert_migration_database()
    inspector = sa.inspect(connection)
    required = {"size", "color"}
    existing = {column["name"] for column in inspector.get_columns("product_variants")}
    if not required.issubset(existing):
        raise RuntimeError("product_variants is missing expected legacy columns.")
    if "attributes" in existing or "unit_of_measure" in existing:
        raise RuntimeError("Product variant generalization appears partially applied; inspect schema first.")

    op.add_column(
        "product_variants",
        sa.Column(
            "attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "product_variants",
        sa.Column(
            "unit_of_measure",
            sa.String(length=30),
            nullable=False,
            server_default="piece",
        ),
    )

    # Preserve each existing garment variant's size/colour semantics
    # in the new flexible attribute map before allowing NULL legacy fields.
    op.execute(sa.text("""
        UPDATE public.product_variants
        SET attributes = jsonb_strip_nulls(
            jsonb_build_object(
                'size', NULLIF(size, ''),
                'color', NULLIF(color, '')
            )
        )
    """))

    op.alter_column("product_variants", "size", existing_type=sa.String(length=30), nullable=True)
    op.alter_column("product_variants", "color", existing_type=sa.String(length=50), nullable=True)

    duplicate_attribute_sets = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1
            FROM public.product_variants
            GROUP BY business_id, product_id, attributes
            HAVING COUNT(*) > 1
        )
    """)).scalar_one()
    if duplicate_attribute_sets:
        raise RuntimeError(
            "Migration stopped: duplicate variant attribute sets were found "
            "after backfilling legacy size/colour values. Resolve duplicates "
            "before retrying this migration."
        )

    # The prior colour/size unique constraint is retained for legacy rows.
    # This additional constraint protects arbitrary attribute combinations.
    op.create_unique_constraint(
        "uq_variant_business_product_attributes",
        "product_variants",
        ["business_id", "product_id", "attributes"],
    )


def downgrade() -> None:
    connection = _assert_migration_database()
    has_non_legacy_data = connection.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1
            FROM public.product_variants
            WHERE (attributes - 'size' - 'color') <> '{}'::jsonb
               OR unit_of_measure <> 'piece'
               OR NOT (attributes ? 'size')
               OR NOT (attributes ? 'color')
        )
    """)).scalar_one()
    if has_non_legacy_data:
        raise RuntimeError(
            "Downgrade refused: custom variant attributes or non-piece units "
            "exist and cannot be represented safely by the legacy schema."
        )

    op.drop_constraint(
        "uq_variant_business_product_attributes",
        "product_variants",
        type_="unique",
    )
    op.execute(sa.text("""
        UPDATE public.product_variants
        SET size = COALESCE(NULLIF(attributes ->> 'size', ''), 'One Size'),
            color = COALESCE(NULLIF(attributes ->> 'color', ''), 'Default')
        WHERE size IS NULL OR color IS NULL
    """))
    op.alter_column("product_variants", "size", existing_type=sa.String(length=30), nullable=False)
    op.alter_column("product_variants", "color", existing_type=sa.String(length=50), nullable=False)
    op.drop_column("product_variants", "unit_of_measure")
    op.drop_column("product_variants", "attributes")
