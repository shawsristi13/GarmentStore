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
            SELECT id, return_id, sale_item_id,
                   quantity, refund_amount, restock
            FROM sales_return_items
            ORDER BY id
        """)).mappings().all()

    print(f"Local return items: {len(rows)}")

    if len(rows) != 2:
        raise ValueError("Expected exactly 2 return items.")

    with neon_engine.begin() as conn:
        existing = conn.execute(
            text("SELECT COUNT(*) FROM public.sales_return_items")
        ).scalar_one()

        if existing != 0:
            raise ValueError(
                f"Neon already contains {existing} return items. "
                "Migration stopped."
            )

        return_ids = {
            r[0] for r in conn.execute(
                text("SELECT id FROM public.sales_returns")
            ).all()
        }

        sale_item_ids = {
            r[0] for r in conn.execute(
                text("SELECT id FROM public.sale_items")
            ).all()
        }

        for row in rows:
            if row["return_id"] not in return_ids:
                raise ValueError(
                    f"Return ID {row['return_id']} missing in Neon."
                )

            if row["sale_item_id"] not in sale_item_ids:
                raise ValueError(
                    f"Sale item ID {row['sale_item_id']} missing in Neon."
                )

        conn.execute(
            text("""
                INSERT INTO public.sales_return_items
                (id, return_id, sale_item_id, quantity,
                 refund_amount, restock)
                VALUES
                (:id, :return_id, :sale_item_id, :quantity,
                 :refund_amount, :restock)
            """),
            rows
        )

        sequence = conn.execute(text("""
            SELECT pg_get_serial_sequence(
                'public.sales_return_items', 'id'
            )
        """)).scalar_one()

        if sequence:
            conn.execute(
                text("""
                    SELECT setval(
                        CAST(:sequence AS regclass),
                        (SELECT MAX(id) FROM public.sales_return_items),
                        true
                    )
                """),
                {"sequence": sequence}
            )

        count = conn.execute(
            text("SELECT COUNT(*) FROM public.sales_return_items")
        ).scalar_one()

        if count != 2:
            raise ValueError("Neon verification failed.")

    print("\nNEON VERIFICATION")
    print("-----------------")
    print(f"Return items inserted: {count}")
    print("Migration completed successfully.")

finally:
    neon_engine.dispose()