from sqlalchemy import text
from database.db import engine

with engine.connect() as connection:

    identity = connection.execute(text("""
        SELECT
            current_database() AS database_name,
            current_user AS database_user,
            current_schema() AS schema_name,
            inet_server_addr() AS server_address,
            inet_server_port() AS server_port
    """)).mappings().first()

    print("\nDATABASE IDENTITY:")
    print(dict(identity))

    counts = connection.execute(text("""
        SELECT
            (SELECT COUNT(*) FROM public.products) AS products,
            (SELECT COUNT(*) FROM public.product_variants) AS variants,
            (SELECT COALESCE(SUM(stock_quantity), 0)
             FROM public.product_variants) AS stock
    """)).mappings().first()

    print("\nDATABASE RECORDS:")
    print(dict(counts))