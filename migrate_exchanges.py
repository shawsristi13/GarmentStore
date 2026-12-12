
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
    # Read local exchange records
    with local_engine.connect() as conn:

        exchanges = conn.execute(text("""
            SELECT
                id,
                exchange_number,
                sale_id,
                exchange_date,
                customer_name,
                additional_payment,
                refund_amount,
                payment_method,
                reason,
                notes,
                created_at
            FROM exchanges
            ORDER BY id
        """)).mappings().all()

        items = conn.execute(text("""
            SELECT
                id,
                exchange_id,
                original_sale_item_id,
                replacement_variant_id,
                quantity,
                original_unit_price,
                replacement_unit_price
            FROM exchange_items
            ORDER BY id
        """)).mappings().all()

    print(f"Local exchanges: {len(exchanges)}")
    print(f"Local exchange items: {len(items)}")

    # Validate local records
    if len(exchanges) != 3:
        raise ValueError("Expected exactly 3 local exchanges.")

    if len(items) != 3:
        raise ValueError("Expected exactly 3 local exchange items.")

    # Begin Neon migration transaction
    with neon_engine.begin() as conn:

        # Ensure target tables are empty
        exchange_count = conn.execute(
            text("SELECT COUNT(*) FROM public.exchanges")
        ).scalar_one()

        item_count = conn.execute(
            text("SELECT COUNT(*) FROM public.exchange_items")
        ).scalar_one()

        if exchange_count != 0:
            raise ValueError(
                f"Neon exchanges already contains {exchange_count} records."
            )

        if item_count != 0:
            raise ValueError(
                f"Neon exchange_items already contains {item_count} records."
            )

        # Get existing parent IDs from Neon
        sale_ids = {
            row[0]
            for row in conn.execute(
                text("SELECT id FROM public.sales")
            ).all()
        }

        sale_item_ids = {
            row[0]
            for row in conn.execute(
                text("SELECT id FROM public.sale_items")
            ).all()
        }

        variant_ids = {
            row[0]
            for row in conn.execute(
                text("SELECT id FROM public.product_variants")
            ).all()
        }

        # Validate exchange references
        for row in exchanges:
            if row["sale_id"] not in sale_ids:
                raise ValueError(
                    f"Sale ID {row['sale_id']} is missing in Neon."
                )

        # Validate exchange-item references
        for row in items:

            if row["exchange_id"] not in {
                exchange["id"] for exchange in exchanges
            }:
                raise ValueError(
                    f"Exchange ID {row['exchange_id']} is missing locally."
                )

            if row["original_sale_item_id"] not in sale_item_ids:
                raise ValueError(
                    f"Sale item ID {row['original_sale_item_id']} "
                    "is missing in Neon."
                )

            if row["replacement_variant_id"] not in variant_ids:
                raise ValueError(
                    f"Replacement variant ID "
                    f"{row['replacement_variant_id']} is missing in Neon."
                )

        # Insert exchanges first
        conn.execute(
            text("""
                INSERT INTO public.exchanges (
                    id,
                    exchange_number,
                    sale_id,
                    exchange_date,
                    customer_name,
                    additional_payment,
                    refund_amount,
                    payment_method,
                    reason,
                    notes,
                    created_at
                )
                VALUES (
                    :id,
                    :exchange_number,
                    :sale_id,
                    :exchange_date,
                    :customer_name,
                    :additional_payment,
                    :refund_amount,
                    :payment_method,
                    :reason,
                    :notes,
                    :created_at
                )
            """),
            exchanges
        )

        print("Exchanges inserted:", len(exchanges))

        # Insert exchange items
        conn.execute(
            text("""
                INSERT INTO public.exchange_items (
                    id,
                    exchange_id,
                    original_sale_item_id,
                    replacement_variant_id,
                    quantity,
                    original_unit_price,
                    replacement_unit_price
                )
                VALUES (
                    :id,
                    :exchange_id,
                    :original_sale_item_id,
                    :replacement_variant_id,
                    :quantity,
                    :original_unit_price,
                    :replacement_unit_price
                )
            """),
            items
        )

        print("Exchange items inserted:", len(items))

        # Synchronize identity sequences
        for table in ["exchanges", "exchange_items"]:

            sequence = conn.execute(
                text("""
                    SELECT pg_get_serial_sequence(:table_name, 'id')
                """),
                {"table_name": f"public.{table}"}
            ).scalar_one()

            if sequence:
                conn.execute(
                    text(f"""
                        SELECT setval(
                            CAST(:sequence AS regclass),
                            (SELECT MAX(id) FROM public.{table}),
                            true
                        )
                    """),
                    {"sequence": sequence}
                )

        # Verify migration
        final_exchange_count = conn.execute(
            text("SELECT COUNT(*) FROM public.exchanges")
        ).scalar_one()

        final_item_count = conn.execute(
            text("SELECT COUNT(*) FROM public.exchange_items")
        ).scalar_one()

        if final_exchange_count != 3:
            raise ValueError("Exchange verification failed.")

        if final_item_count != 3:
            raise ValueError("Exchange-item verification failed.")

    # Success message
    print("\nNEON VERIFICATION")
    print("-----------------")
    print(f"Exchanges: {final_exchange_count}")
    print(f"Exchange items: {final_item_count}")
    print("\nExchange migration completed successfully.")

finally:
    neon_engine.dispose()
