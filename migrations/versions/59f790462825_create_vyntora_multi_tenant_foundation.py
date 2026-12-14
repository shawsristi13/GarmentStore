"""Create VYNTORA multi-tenant foundation.

Revision ID: 59f790462825
"""

from uuid import UUID

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "59f790462825"
down_revision = None
branch_labels = None
depends_on = None


BUSINESS_ID = UUID("a8e4d9c2-7b31-4f65-9a20-1c8d6e3f5b72")


# ============================================================
# TABLE DEFINITIONS
# ============================================================

BUSINESS_TABLES = [
    "products",
    "product_variants",
    "suppliers",
    "purchases",
    "purchase_items",
    "sales",
    "sale_items",
    "sales_returns",
    "sales_return_items",
    "exchanges",
    "exchange_items",
    "expenses",
    "inventory_movements",
]


# ============================================================
# EXISTING FOREIGN KEYS
#
# These names follow PostgreSQL's standard naming convention.
# Verify them against the recovery database before migration.
# ============================================================

LEGACY_FOREIGN_KEYS = [
    {
        "table": "product_variants",
        "column": "product_id",
        "constraint": "product_variants_product_id_fkey",
        "referred_table": "products",
        "ondelete": "RESTRICT",
    },
    {
        "table": "inventory_movements",
        "column": "variant_id",
        "constraint": "inventory_movements_variant_id_fkey",
        "referred_table": "product_variants",
        "ondelete": "RESTRICT",
    },
    {
        "table": "purchases",
        "column": "supplier_id",
        "constraint": "purchases_supplier_id_fkey",
        "referred_table": "suppliers",
        "ondelete": "RESTRICT",
    },
    {
        "table": "purchase_items",
        "column": "purchase_id",
        "constraint": "purchase_items_purchase_id_fkey",
        "referred_table": "purchases",
        "ondelete": "CASCADE",
    },
    {
        "table": "purchase_items",
        "column": "variant_id",
        "constraint": "purchase_items_variant_id_fkey",
        "referred_table": "product_variants",
        "ondelete": "RESTRICT",
    },
    {
        "table": "sale_items",
        "column": "sale_id",
        "constraint": "sale_items_sale_id_fkey",
        "referred_table": "sales",
        "ondelete": "CASCADE",
    },
    {
        "table": "sale_items",
        "column": "variant_id",
        "constraint": "sale_items_variant_id_fkey",
        "referred_table": "product_variants",
        "ondelete": "RESTRICT",
    },
    {
        "table": "sales_returns",
        "column": "sale_id",
        "constraint": "sales_returns_sale_id_fkey",
        "referred_table": "sales",
        "ondelete": "RESTRICT",
    },
    {
        "table": "sales_return_items",
        "column": "return_id",
        "constraint": "sales_return_items_return_id_fkey",
        "referred_table": "sales_returns",
        "ondelete": "CASCADE",
    },
    {
        "table": "sales_return_items",
        "column": "sale_item_id",
        "constraint": "sales_return_items_sale_item_id_fkey",
        "referred_table": "sale_items",
        "ondelete": "RESTRICT",
    },
    {
        "table": "exchanges",
        "column": "sale_id",
        "constraint": "exchanges_sale_id_fkey",
        "referred_table": "sales",
        "ondelete": "RESTRICT",
    },
    {
        "table": "exchange_items",
        "column": "exchange_id",
        "constraint": "exchange_items_exchange_id_fkey",
        "referred_table": "exchanges",
        "ondelete": "CASCADE",
    },
    {
        "table": "exchange_items",
        "column": "original_sale_item_id",
        "constraint": "exchange_items_original_sale_item_id_fkey",
        "referred_table": "sale_items",
        "ondelete": "RESTRICT",
    },
    {
        "table": "exchange_items",
        "column": "replacement_variant_id",
        "constraint": "exchange_items_replacement_variant_id_fkey",
        "referred_table": "product_variants",
        "ondelete": "RESTRICT",
    },
]


# ============================================================
# COMPOSITE UNIQUE CONSTRAINTS
# ============================================================

PARENT_COMPOSITE_UNIQUES = {
    "products": "uq_products_business_id_id",
    "product_variants": "uq_product_variants_business_id_id",
    "suppliers": "uq_suppliers_business_id_id",
    "purchases": "uq_purchases_business_id_id",
    "sales": "uq_sales_business_id_id",
    "sale_items": "uq_sale_items_business_id_id",
    "sales_returns": "uq_sales_returns_business_id_id",
    "exchanges": "uq_exchanges_business_id_id",
}


# ============================================================
# COMPOSITE TENANT FOREIGN KEYS
# ============================================================

COMPOSITE_FOREIGN_KEYS = [
    (
        "product_variants",
        ["business_id", "product_id"],
        "products",
        ["business_id", "id"],
        "fk_variant_business_product",
        "RESTRICT",
    ),
    (
        "inventory_movements",
        ["business_id", "variant_id"],
        "product_variants",
        ["business_id", "id"],
        "fk_inventory_movement_business_variant",
        "RESTRICT",
    ),
    (
        "purchases",
        ["business_id", "supplier_id"],
        "suppliers",
        ["business_id", "id"],
        "fk_purchase_business_supplier",
        "RESTRICT",
    ),
    (
        "purchase_items",
        ["business_id", "purchase_id"],
        "purchases",
        ["business_id", "id"],
        "fk_purchase_item_business_purchase",
        "CASCADE",
    ),
    (
        "purchase_items",
        ["business_id", "variant_id"],
        "product_variants",
        ["business_id", "id"],
        "fk_purchase_item_business_variant",
        "RESTRICT",
    ),
    (
        "sale_items",
        ["business_id", "sale_id"],
        "sales",
        ["business_id", "id"],
        "fk_sale_item_business_sale",
        "CASCADE",
    ),
    (
        "sale_items",
        ["business_id", "variant_id"],
        "product_variants",
        ["business_id", "id"],
        "fk_sale_item_business_variant",
        "RESTRICT",
    ),
    (
        "sales_returns",
        ["business_id", "sale_id"],
        "sales",
        ["business_id", "id"],
        "fk_sales_return_business_sale",
        "RESTRICT",
    ),
    (
        "sales_return_items",
        ["business_id", "return_id"],
        "sales_returns",
        ["business_id", "id"],
        "fk_sales_return_item_business_return",
        "CASCADE",
    ),
    (
        "sales_return_items",
        ["business_id", "sale_item_id"],
        "sale_items",
        ["business_id", "id"],
        "fk_sales_return_item_business_sale_item",
        "RESTRICT",
    ),
    (
        "exchanges",
        ["business_id", "sale_id"],
        "sales",
        ["business_id", "id"],
        "fk_exchange_business_sale",
        "RESTRICT",
    ),
    (
        "exchange_items",
        ["business_id", "exchange_id"],
        "exchanges",
        ["business_id", "id"],
        "fk_exchange_item_business_exchange",
        "CASCADE",
    ),
    (
        "exchange_items",
        ["business_id", "original_sale_item_id"],
        "sale_items",
        ["business_id", "id"],
        "fk_exchange_item_business_sale_item",
        "RESTRICT",
    ),
    (
        "exchange_items",
        ["business_id", "replacement_variant_id"],
        "product_variants",
        ["business_id", "id"],
        "fk_exchange_item_business_variant",
        "RESTRICT",
    ),
]


# ============================================================
# EXISTING GLOBAL UNIQUE CONSTRAINTS
# ============================================================

LEGACY_UNIQUE_CONSTRAINTS = [
    ("exchanges", "exchanges_exchange_number_key"),
    ("product_variants", "product_variants_sku_key"),
    ("product_variants", "uq_variant_product_size_color"),
    ("sales", "sales_invoice_number_key"),
    ("sales_returns", "sales_returns_return_number_key"),
]


# ============================================================
# NEW TENANT-SCOPED UNIQUE CONSTRAINTS
# ============================================================

TENANT_UNIQUE_CONSTRAINTS = [
    (
        "product_variants",
        ["business_id", "sku"],
        "uq_product_variants_business_sku",
    ),
    (
        "product_variants",
        ["business_id", "product_id", "color", "size"],
        "uq_variant_business_product_color_size",
    ),
    (
        "sales",
        ["business_id", "invoice_number"],
        "uq_sales_business_invoice",
    ),
    (
        "sales_returns",
        ["business_id", "return_number"],
        "uq_sales_returns_business_number",
    ),
    (
        "exchanges",
        ["business_id", "exchange_number"],
        "uq_exchanges_business_number",
    ),
]


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def create_composite_foreign_keys():

    for (
        table,
        local_columns,
        referred_table,
        referred_columns,
        constraint_name,
        ondelete,
    ) in COMPOSITE_FOREIGN_KEYS:

        op.create_foreign_key(
            constraint_name,
            table,
            referred_table,
            local_columns,
            referred_columns,
            ondelete=ondelete,
        )


def drop_composite_foreign_keys():

    for (
        table,
        local_columns,
        referred_table,
        referred_columns,
        constraint_name,
        ondelete,
    ) in reversed(COMPOSITE_FOREIGN_KEYS):

        op.drop_constraint(
            constraint_name,
            table,
            type_="foreignkey",
        )


def drop_legacy_foreign_keys():

    for fk in LEGACY_FOREIGN_KEYS:

        op.drop_constraint(
            fk["constraint"],
            fk["table"],
            type_="foreignkey",
        )


def restore_legacy_foreign_keys():

    for fk in LEGACY_FOREIGN_KEYS:

        op.create_foreign_key(
            fk["constraint"],
            fk["table"],
            fk["referred_table"],
            [fk["column"]],
            ["id"],
            ondelete=fk["ondelete"],
        )


# ============================================================
# UPGRADE
# ============================================================

def upgrade():

    # --------------------------------------------------------
    # 1. BUSINESSES
    # --------------------------------------------------------

    op.create_table(
        "businesses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column(
            "business_type",
            sa.String(50),
            nullable=False,
            server_default="general",
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="trial",
        ),
        sa.Column(
            "timezone",
            sa.String(50),
            nullable=False,
            server_default="Asia/Kolkata",
        ),
        sa.Column(
            "currency",
            sa.String(3),
            nullable=False,
            server_default="INR",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('trial', 'active', 'suspended')",
            name="ck_business_status",
        ),
        sa.UniqueConstraint(
            "slug",
            name="uq_businesses_slug",
        ),
    )

    # --------------------------------------------------------
    # 2. USERS
    # --------------------------------------------------------

    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_users_email",
        "users",
        ["email"],
        unique=True,
    )

    # --------------------------------------------------------
    # 3. BUSINESS MEMBERSHIPS
    # --------------------------------------------------------

    op.create_table(
        "business_memberships",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "business_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "businesses.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="active",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "business_id",
            "user_id",
            name="uq_business_user_membership",
        ),
        sa.CheckConstraint(
            "role IN ('owner', 'manager', 'staff')",
            name="ck_membership_role",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'invited', 'suspended')",
            name="ck_membership_status",
        ),
    )

    op.create_index(
        "ix_business_memberships_business_id",
        "business_memberships",
        ["business_id"],
    )

    op.create_index(
        "ix_business_memberships_user_id",
        "business_memberships",
        ["user_id"],
    )

    # --------------------------------------------------------
    # 4. EMAIL VERIFICATION TOKENS
    # --------------------------------------------------------

    op.create_table(
        "email_verification_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "used_at",
            sa.DateTime(timezone=True),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "token_hash",
            name="uq_email_verification_token_hash",
        ),
    )

    op.create_index(
        "ix_email_verification_user_expires",
        "email_verification_tokens",
        ["user_id", "expires_at"],
    )

    # --------------------------------------------------------
    # 5. FIRST BUSINESS: VASTRAYA
    # --------------------------------------------------------

    businesses = sa.table(
        "businesses",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String),
        sa.column("slug", sa.String),
        sa.column("business_type", sa.String),
        sa.column("status", sa.String),
        sa.column("timezone", sa.String),
        sa.column("currency", sa.String),
    )

    op.bulk_insert(
        businesses,
        [
            {
                "id": BUSINESS_ID,
                "name": "VASTRAYA",
                "slug": "vastraya",
                "business_type": "garment_retail",
                "status": "active",
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            }
        ],
    )

    # --------------------------------------------------------
    # 6. ADD BUSINESS_ID TO EXISTING TABLES
    # --------------------------------------------------------

    for table in BUSINESS_TABLES:

        op.add_column(
            table,
            sa.Column(
                "business_id",
                postgresql.UUID(as_uuid=True),
                nullable=True,
            ),
        )

        op.execute(
            sa.text(
                f"""
                UPDATE {table}
                SET business_id = :business_id
                WHERE business_id IS NULL
                """
            ).bindparams(
                business_id=BUSINESS_ID,
            )
        )

        op.alter_column(
            table,
            "business_id",
            existing_type=postgresql.UUID(as_uuid=True),
            nullable=False,
        )

        op.create_foreign_key(
            f"fk_{table}_business_id",
            table,
            "businesses",
            ["business_id"],
            ["id"],
            ondelete="RESTRICT",
        )

        op.create_index(
            f"ix_{table}_business_id",
            table,
            ["business_id"],
        )

    # --------------------------------------------------------
    # 7. COMPOSITE UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    for table, constraint_name in PARENT_COMPOSITE_UNIQUES.items():

        op.create_unique_constraint(
            constraint_name,
            table,
            ["business_id", "id"],
        )

    # --------------------------------------------------------
    # 8. DROP OLD FOREIGN KEYS
    # --------------------------------------------------------

    drop_legacy_foreign_keys()

    # --------------------------------------------------------
    # 9. CREATE TENANT-AWARE FOREIGN KEYS
    # --------------------------------------------------------

    create_composite_foreign_keys()

    # --------------------------------------------------------
    # 10. DROP OLD GLOBAL UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    for table, constraint_name in LEGACY_UNIQUE_CONSTRAINTS:

        op.drop_constraint(
            constraint_name,
            table,
            type_="unique",
        )

    # --------------------------------------------------------
    # 11. CREATE TENANT-SCOPED UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    for table, columns, constraint_name in TENANT_UNIQUE_CONSTRAINTS:

        op.create_unique_constraint(
            constraint_name,
            table,
            columns,
        )


# ============================================================
# DOWNGRADE
# ============================================================

def downgrade():

    # --------------------------------------------------------
    # 1. DROP TENANT-SCOPED UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    for table, columns, constraint_name in reversed(
        TENANT_UNIQUE_CONSTRAINTS
    ):

        op.drop_constraint(
            constraint_name,
            table,
            type_="unique",
        )

    # --------------------------------------------------------
    # 2. DROP COMPOSITE FOREIGN KEYS
    # --------------------------------------------------------

    drop_composite_foreign_keys()

    # --------------------------------------------------------
    # 3. RESTORE ORIGINAL GLOBAL UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    op.create_unique_constraint(
        "exchanges_exchange_number_key",
        "exchanges",
        ["exchange_number"],
    )

    op.create_unique_constraint(
        "product_variants_sku_key",
        "product_variants",
        ["sku"],
    )

    op.create_unique_constraint(
        "uq_variant_product_size_color",
        "product_variants",
        ["product_id", "size", "color"],
    )

    op.create_unique_constraint(
        "sales_invoice_number_key",
        "sales",
        ["invoice_number"],
    )

    op.create_unique_constraint(
        "sales_returns_return_number_key",
        "sales_returns",
        ["return_number"],
    )

    # --------------------------------------------------------
    # 4. RESTORE ORIGINAL FOREIGN KEYS
    # --------------------------------------------------------

    restore_legacy_foreign_keys()

    # --------------------------------------------------------
    # 5. DROP COMPOSITE UNIQUE CONSTRAINTS
    # --------------------------------------------------------

    for table, constraint_name in reversed(
        list(PARENT_COMPOSITE_UNIQUES.items())
    ):

        op.drop_constraint(
            constraint_name,
            table,
            type_="unique",
        )

    # --------------------------------------------------------
    # 6. REMOVE BUSINESS_ID FROM EXISTING TABLES
    # --------------------------------------------------------

    for table in reversed(BUSINESS_TABLES):

        op.drop_index(
            f"ix_{table}_business_id",
            table_name=table,
        )

        op.drop_constraint(
            f"fk_{table}_business_id",
            table,
            type_="foreignkey",
        )

        op.drop_column(
            table,
            "business_id",
        )

    # --------------------------------------------------------
    # 7. DROP IDENTITY TABLES
    # --------------------------------------------------------

    op.drop_index(
        "ix_email_verification_user_expires",
        table_name="email_verification_tokens",
    )

    op.drop_table("email_verification_tokens")

    op.drop_index(
        "ix_business_memberships_user_id",
        table_name="business_memberships",
    )

    op.drop_index(
        "ix_business_memberships_business_id",
        table_name="business_memberships",
    )

    op.drop_table("business_memberships")

    op.drop_index(
        "ix_users_email",
        table_name="users",
    )

    op.drop_table("users")

    op.drop_table("businesses")