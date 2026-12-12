import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from database.db import engine as local_engine

load_dotenv(override=True)

# --------------------------------------------------
# NEON CONNECTION
# --------------------------------------------------

required = [
    "NEON_DB_HOST",
    "NEON_DB_NAME",
    "NEON_DB_USER",
    "NEON_DB_PASSWORD",
]

missing = [key for key in required if not os.getenv(key)]

if missing:
    raise ValueError("Missing Neon settings: " + ", ".join(missing))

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
# READ LOCAL DATA
# --------------------------------------------------

with local_engine.connect() as connection:

    purchases = [
        dict(row)
        for row in connection.execute(text("""
            SELECT
                id,
                supplier_id,
                invoice_number,
                purchase_date,
                total_amount,
                notes,
                created_at
            FROM public.purchases
            ORDER BY id
        """)).mappings()
    ]

    purchase_items = [
        dict(row)
        for row in connection.execute(text("""
            SELECT
                id,
                purchase_id,
                variant_id,
                quantity,
                purchase_price,
                subtotal
            FROM public.purchase_items
            ORDER BY id
        """)).mappings()
    ]

print("Local purchases:", len(purchases))
print("Local purchase items:", len(purchase_items))

if len(purchases) != 3 or len(purchase_items) != 8:
    raise RuntimeError("Unexpected local record counts. Migration stopped.")


# --------------------------------------------------
# MIGRATE TO NEON
# --------------------------------------------------

with neon_engine.begin() as connection:

    # Ensure target tables are empty.
    existing_purchases = connection.execute(text("""
        SELECT COUNT(*) FROM public.purchases
    """)).scalar_one()

    existing_items = connection.execute(text("""
        SELECT COUNT(*) FROM public.purchase_items
    """)).scalar_one()

    if existing_purchases != 0 or existing_items != 0:
        raise RuntimeError(
            "Neon purchase tables are not empty. "
            "Migration stopped without inserting anything."
        )

    # Verify referenced suppliers and variants.
    supplier_ids = {row["supplier_id"] for row in purchases}
    variant_ids = {row["variant_id"] for row in purchase_items}

    valid_suppliers = set(connection.execute(text("""
        SELECT id FROM public.suppliers
    """)).scalars().all())

    valid_variants = set(connection.execute(text("""
        SELECT id FROM public.product_variants
    """)).scalars().all())

    if not supplier_ids.issubset(valid_suppliers):
        raise RuntimeError("A referenced supplier is missing in Neon.")

    if not variant_ids.issubset(valid_variants):
        raise RuntimeError("A referenced variant is missing in Neon.")

    # Insert parent purchases first.
    connection.execute(text("""
        INSERT INTO public.purchases (
            id,
            supplier_id,
            invoice_number,
            purchase_date,
            total_amount,
            notes,
            created_at
        )
        VALUES (
            :id,
            :supplier_id,
            :invoice_number,
            :purchase_date,
            :total_amount,
            :notes,
            :created_at
        )
    """), purchases)

    print("Purchases inserted:", len(purchases))

    # Insert child purchase items.
    connection.execute(text("""
        INSERT INTO public.purchase_items (
            id,
            purchase_id,
            variant_id,
            quantity,
            purchase_price,
            subtotal
        )
        VALUES (
            :id,
            :purchase_id,
            :variant_id,
            :quantity,
            :purchase_price,
            :subtotal
        )
    """), purchase_items)

    print("Purchase items inserted:", len(purchase_items))

    # Synchronize identity sequences.
    for table in ("purchases", "purchase_items"):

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


# --------------------------------------------------
# VERIFY
# --------------------------------------------------

with neon_engine.connect() as connection:

    purchase_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.purchases
    """)).scalar_one()

    item_count = connection.execute(text("""
        SELECT COUNT(*) FROM public.purchase_items
    """)).scalar_one()

    print("\nNEON VERIFICATION")
    print("-----------------")
    print("Purchases:", purchase_count)
    print("Purchase items:", item_count)

    print("\nPurchase records:")

    rows = connection.execute(text("""
        SELECT id, supplier_id, invoice_number, total_amount
        FROM public.purchases
        ORDER BY id
    """))

    for row in rows:
        print(row)

neon_engine.dispose()

print("\nPurchase migration completed successfully.")