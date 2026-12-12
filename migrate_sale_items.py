import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from database.db import engine as local_engine

load_dotenv(override=True)

required = [
    "NEON_DB_HOST",
    "NEON_DB_NAME",
    "NEON_DB_USER",
    "NEON_DB_PASSWORD",
]

for key in required:
    if not os.getenv(key):
        raise ValueError(f"Missing {key} in .env")

neon_url = (
    f"postgresql+psycopg2://{os.getenv('NEON_DB_USER')}:"
    f"{os.getenv('NEON_DB_PASSWORD')}@"
    f"{os.getenv('NEON_DB_HOST')}:"
    f"{os.getenv('NEON_DB_PORT', '5432')}/"
    f"{os.getenv('NEON_DB_NAME')}?sslmode=require"
)

neon_engine = create_engine(neon_url)

try:
    with local_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, sale_id, variant_id, quantity,
                   selling_price, subtotal
            FROM sale_items
            ORDER BY id
        """)).mappings().all()

    print(f"Local sale items: {len(rows)}")

    if len(rows) != 4:
        raise ValueError("Expected exactly 4 local sale items. Stopping.")

    with neon_engine.begin() as conn:
        existing = conn.execute(
            text("SELECT COUNT(*) FROM public.sale_items")
        ).scalar_one()

        if existing != 0:
            raise ValueError(
                f"Neon already contains {existing} sale items. "
                "Migration stopped to prevent duplicates."
            )

        sale_ids = {
            row[0] for row in conn.execute(
                text("SELECT id FROM public.sales")
            ).all()
        }

        variant_ids = {
            row[0] for row in conn.execute(
                text("SELECT id FROM public.product_variants")
            ).all()
        }

        for row in rows:
            if row["sale_id"] not in sale_ids:
                raise ValueError(
                    f"Sale ID {row['sale_id']} missing in Neon."
                )

            if row["variant_id"] not in variant_ids:
                raise ValueError(
                    f"Variant ID {row['variant_id']} missing in Neon."
                )

        conn.execute(
            text("""
                INSERT INTO public.sale_items
                (id, sale_id, variant_id, quantity, selling_price, subtotal)
                VALUES
                (:id, :sale_id, :variant_id, :quantity,
                 :selling_price, :subtotal)
            """),
            rows
        )

        conn.execute(text("""
            SELECT setval(
                pg_get_serial_sequence('public.sale_items', 'id'),
                (SELECT MAX(id) FROM public.sale_items),
                true
            )
        """))

        count = conn.execute(
            text("SELECT COUNT(*) FROM public.sale_items")
        ).scalar_one()

        if count != 4:
            raise ValueError("Neon verification failed.")

    print("\nNEON VERIFICATION")
    print("-----------------")
    print(f"Sale items inserted: {count}")
    print("Sale-item migration completed successfully.")

finally:
    neon_engine.dispose()