from database.db import engine
from sqlalchemy import text

with engine.connect() as connection:

    print("\nDATABASE TIMEZONE:")
    print(connection.execute(text("SHOW timezone")).scalar())

    print("\nPRODUCT CREATED_AT TYPE:")
    result = connection.execute(text("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'products'
          AND column_name = 'created_at'
    """))
    print(result.fetchall())

    print("\nVARIANT CREATED_AT TYPE:")
    result = connection.execute(text("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'product_variants'
          AND column_name = 'created_at'
    """))
    print(result.fetchall())