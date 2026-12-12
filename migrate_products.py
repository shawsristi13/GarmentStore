import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from database.db import engine as local_engine


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

IST = ZoneInfo("Asia/Kolkata")

required_settings = [
    "NEON_DB_HOST",
    "NEON_DB_NAME",
    "NEON_DB_USER",
    "NEON_DB_PASSWORD",
]

missing = [
    key for key in required_settings
    if not os.getenv(key)
]

if missing:
    raise ValueError(
        "Missing Neon settings in .env: " + ", ".join(missing)
    )


neon_url = URL.create(
    drivername="postgresql+psycopg2",
    username=os.getenv("NEON_DB_USER"),
    password=os.getenv("NEON_DB_PASSWORD"),
    host=os.getenv("NEON_DB_HOST"),
    port=int(os.getenv("NEON_DB_PORT", "5432")),
    database=os.getenv("NEON_DB_NAME"),
)

neon_engine = create_engine(
    neon_url,
    pool_pre_ping=True,
    connect_args={"sslmode": "require"},
)


# --------------------------------------------------
# TIMESTAMP CONVERSION
# --------------------------------------------------

def convert_timestamp(value):
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=IST)

    return value


# --------------------------------------------------
# READ LOCAL DATA
# --------------------------------------------------

print("\nReading local products and variants...")

with local_engine.connect() as connection:

    products = connection.execute(text("""
        SELECT
            id,
            name,
            category,
            brand,
            description,
            is_active,
            created_at
        FROM public.products
        ORDER BY id
    """)).mappings().all()

    variants = connection.execute(text("""
        SELECT
            id,
            product_id,
            sku,
            size,
            color,
            purchase_price,
            selling_price,
            quantity,
            stock_quantity,
            low_stock_threshold,
            is_active,
            created_at
        FROM public.product_variants
        ORDER BY id
    """)).mappings().all()


products = [dict(row) for row in products]
variants = [dict(row) for row in variants]

print(f"Local products: {len(products)}")
print(f"Local variants: {len(variants)}")

if len(products) != 9 or len(variants) != 10:
    raise RuntimeError(
        "Unexpected local record counts. "
        "Migration stopped to avoid transferring incomplete data."
    )


# Convert local timestamps from IST to timezone-aware values.

for product in products:
    product["created_at"] = convert_timestamp(
        product["created_at"]
    )

for variant in variants:
    variant["created_at"] = convert_timestamp(
        variant["created_at"]
    )


# --------------------------------------------------
# MIGRATE TO NEON
# --------------------------------------------------

print("\nConnecting to Neon...")

with neon_engine.begin() as connection:

    # Safety check: do not overwrite or mix with existing records.

    product_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.products
    """)).scalar_one()

    variant_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.product_variants
    """)).scalar_one()

    if product_count != 0 or variant_count != 0:
        raise RuntimeError(
            "Neon products or variants table is not empty. "
            "Migration stopped without inserting anything."
        )

    # Insert products first.

    product_insert = text("""
        INSERT INTO public.products (
            id,
            name,
            category,
            brand,
            description,
            is_active,
            created_at
        )
        VALUES (
            :id,
            :name,
            :category,
            :brand,
            :description,
            :is_active,
            :created_at
        )
    """)

    connection.execute(product_insert, products)

    print("Products inserted:", len(products))

    # Insert variants after their parent products.

    variant_insert = text("""
        INSERT INTO public.product_variants (
            id,
            product_id,
            sku,
            size,
            color,
            purchase_price,
            selling_price,
            quantity,
            stock_quantity,
            low_stock_threshold,
            is_active,
            created_at
        )
        VALUES (
            :id,
            :product_id,
            :sku,
            :size,
            :color,
            :purchase_price,
            :selling_price,
            :quantity,
            :stock_quantity,
            :low_stock_threshold,
            :is_active,
            :created_at
        )
    """)

    connection.execute(variant_insert, variants)

    print("Variants inserted:", len(variants))

    # Synchronize identity sequences.

    for table in ("products", "product_variants"):

        sequence = connection.execute(
            text("""
                SELECT pg_get_serial_sequence(
                    :table_name,
                    'id'
                )
            """),
            {"table_name": f"public.{table}"},
        ).scalar_one()

        if sequence:
            connection.execute(
                text("""
                    SELECT setval(
                        CAST(:sequence AS regclass),
                        (SELECT MAX(id) FROM public.""" + table + """),
                        true
                    )
                """),
                {"sequence": sequence},
            )

print("\nMigration completed successfully.")


# --------------------------------------------------
# VERIFY NEON RECORDS
# --------------------------------------------------

with neon_engine.connect() as connection:

    products_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.products
    """)).scalar_one()

    variants_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.product_variants
    """)).scalar_one()

    print("\nNEON VERIFICATION")
    print("-----------------")
    print("Products:", products_count)
    print("Variants:", variants_count)

    print("\nProduct records:")

    result = connection.execute(text("""
        SELECT id, name, category
        FROM public.products
        ORDER BY id
    """))

    for row in result:
        print(row)

    print("\nVariant records:")

    result = connection.execute(text("""
        SELECT id, product_id, sku, stock_quantity
        FROM public.product_variants
        ORDER BY id
    """))

    for row in result:
        print(row)


neon_engine.dispose()

print("\nDone.")