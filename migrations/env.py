import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url

from database.db import Base

# Register all application models.
import database.models
import database.identity_models


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_migration_url():
    """Require the dedicated Neon migration connection."""

    url = os.getenv("VYNTORA_MIGRATION_DATABASE_URL")

    if not url:
        raise RuntimeError(
            "VYNTORA_MIGRATION_DATABASE_URL is missing."
        )

    parsed_url = make_url(url)

    if parsed_url.drivername not in (
        "postgresql",
        "postgresql+psycopg2",
    ):
        raise RuntimeError("Migration database must be PostgreSQL.")

    if parsed_url.database != "garment_store":
        raise RuntimeError("Expected database: garment_store.")

    if not parsed_url.host:
        raise RuntimeError("Migration database host is missing.")

    if parsed_url.query.get("sslmode") != "require":
        raise RuntimeError("Neon connection must require SSL.")

    return url


def run_migrations_offline():
    """Generate SQL without connecting to the database."""

    database_url = get_migration_url()

    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Execute migrations using the dedicated database connection."""

    database_url = get_migration_url()

    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()