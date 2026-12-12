
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from database.db import engine as local_engine

# Load environment variables
load_dotenv(override=True)

# Check Neon credentials
required = [
    "NEON_DB_HOST",
    "NEON_DB_NAME",
    "NEON_DB_USER",
    "NEON_DB_PASSWORD",
]

for key in required:
    if not os.getenv(key):
        raise ValueError(f"Missing {key} in .env file")

# Connect to Neon
neon_url = (
    f"postgresql+psycopg2://{os.getenv('NEON_DB_USER')}:"
    f"{os.getenv('NEON_DB_PASSWORD')}@"
    f"{os.getenv('NEON_DB_HOST')}:"
    f"{os.getenv('NEON_DB_PORT', '5432')}/"
    f"{os.getenv('NEON_DB_NAME')}?sslmode=require"
)

neon_engine = create_engine(neon_url)

try:
    # Read local inventory movements
    with local_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT
                id,
                variant_id,
                movement_type,
                previous_stock,
                change_quantity,
                new_stock,
                reason,
                created_at
            FROM inventory_movements
            ORDER BY id
        """)).mappings().all()

    print(f"Local inventory movements: {len(rows)}")

    # Validate local records
    if len(rows) != 15:
        raise ValueError(
            "Expected exactly 15 local inventory movements."
        )

    # Start Neon transaction
    with neon_engine.begin() as conn:

        # Ensure Neon table is empty
        existing = conn.execute(
            text("""
                SELECT COUNT(*)
                FROM public.inventory_movements
            """)
        ).scalar_one()

        if existing != 0:
            raise ValueError(
                f"Neon already contains {existing} inventory movements. "
                "Migration stopped to prevent duplicates."
            )

        # Get existing variant IDs
        variant_ids = {
            row[0]
            for row in conn.execute(
                text("SELECT id FROM public.product_variants")
            ).all()
        }

        # Validate foreign keys
        for row in rows:
            if row["variant_id"] not in variant_ids:
                raise ValueError(
                    f"Variant ID {row['variant_id']} is missing in Neon."
                )

        # Insert inventory movements
        conn.execute(
            text("""
                INSERT INTO public.inventory_movements (
                    id,
                    variant_id,
                    movement_type,
                    previous_stock,
                    change_quantity,
                    new_stock,
                    reason,
                    created_at
                )
                VALUES (
                    :id,
                    :variant_id,
                    :movement_type,
                    :previous_stock,
                    :change_quantity,
                    :new_stock,
                    :reason,
                    :created_at
                )
            """),
            rows
        )

        # Synchronize identity sequence
        sequence = conn.execute(
            text("""
                SELECT pg_get_serial_sequence(
                    'public.inventory_movements', 'id'
                )
            """)
        ).scalar_one()

        if sequence:
            conn.execute(
                text("""
                    SELECT setval(
                        CAST(:sequence AS regclass),
                        (SELECT MAX(id)
                         FROM public.inventory_movements),
                        true
                    )
                """),
                {"sequence": sequence}
            )

        # Verify migration
        final_count = conn.execute(
            text("""
                SELECT COUNT(*)
                FROM public.inventory_movements
            """)
        ).scalar_one()

        if final_count != 15:
            raise ValueError(
                "Inventory movement verification failed."
            )

    print("\nNEON VERIFICATION")
    print("-----------------")
    print(f"Inventory movements: {final_count}")
    print("\nInventory migration completed successfully.")

finally:
    neon_engine.dispose()
