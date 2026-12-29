import os
from pathlib import Path
from logging.config import fileConfig

from dotenv import load_dotenv
from alembic import context

from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url


# ============================================================
# PROJECT CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"

# Load environment variables before importing database modules.
# Existing system environment variables take priority.
load_dotenv(dotenv_path=ENV_FILE, override=False)


# ============================================================
# DATABASE MIGRATION SAFETY CONFIGURATION
# ============================================================

EXPECTED_MIGRATION_HOST = (
    "ep-dawn-wildflower-b3nd9e8u-pooler."
    "c-4.ap-southeast-1.aws.neon.tech"
)

EXPECTED_DATABASE = "garment_store"
EXPECTED_MIGRATION_ROLE = "neondb_owner"


# ============================================================
# ALEMBIC CONFIGURATION
# ============================================================

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# ============================================================
# APPLICATION MODEL METADATA
# ============================================================

from database.db import Base

# Register all application models.
import database.models
import database.identity_models

target_metadata = Base.metadata


# ============================================================
# MIGRATION DATABASE URL
# ============================================================

def get_migration_url():
    """
    Retrieve and validate the dedicated migration connection.

    Migrations are restricted to:
        Branch: vyntora-migration-test
        Database: garment_store
        Role: neondb_owner

    The normal application connection is never used here.
    """

    database_url = os.getenv(
        "VYNTORA_MIGRATION_DATABASE_URL"
    )

    if not database_url:
        raise RuntimeError(
            "VYNTORA_MIGRATION_DATABASE_URL is missing. "
            "Configure the dedicated migration connection "
            "in your local .env file."
        )

    try:
        parsed_url = make_url(database_url)

    except Exception as exc:
        raise RuntimeError(
            "VYNTORA_MIGRATION_DATABASE_URL is invalid."
        ) from exc

    # --------------------------------------------------------
    # DATABASE DRIVER
    # --------------------------------------------------------

    if parsed_url.drivername not in (
        "postgresql",
        "postgresql+psycopg2",
    ):
        raise RuntimeError(
            "Migration database must use PostgreSQL."
        )

    # --------------------------------------------------------
    # DATABASE HOST
    # --------------------------------------------------------

    if not parsed_url.host:
        raise RuntimeError(
            "Migration database host is missing."
        )

    if parsed_url.host != EXPECTED_MIGRATION_HOST:
        raise RuntimeError(
            "Alembic migrations are restricted to the "
            "VYNTORA migration-test branch. "
            "Unexpected database endpoint."
        )

    # --------------------------------------------------------
    # DATABASE NAME
    # --------------------------------------------------------

    if parsed_url.database != EXPECTED_DATABASE:
        raise RuntimeError(
            f"Unexpected migration database. "
            f"Expected: {EXPECTED_DATABASE}."
        )

    # --------------------------------------------------------
    # MIGRATION ROLE
    # --------------------------------------------------------

    if parsed_url.username != EXPECTED_MIGRATION_ROLE:
        raise RuntimeError(
            "Alembic must use the dedicated migration role "
            f"'{EXPECTED_MIGRATION_ROLE}'. "
            "The application role must not execute migrations."
        )

    # --------------------------------------------------------
    # SSL REQUIREMENT
    # --------------------------------------------------------

    ssl_mode = parsed_url.query.get("sslmode")

    if ssl_mode != "require":
        raise RuntimeError(
            "Neon migration connection must use sslmode=require."
        )

    return database_url


# ============================================================
# OFFLINE MIGRATIONS
# ============================================================

def run_migrations_offline():
    """
    Configure Alembic for offline SQL generation.

    This mode does not establish a database connection.
    """

    database_url = get_migration_url()

    context.configure(
        url=database_url,
        target_metadata=target_metadata,

        literal_binds=True,
        dialect_opts={
            "paramstyle": "named"
        },

        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# ============================================================
# ONLINE MIGRATIONS
# ============================================================

def run_migrations_online():
    """
    Execute migrations using the dedicated migration connection.

    A separate SQLAlchemy engine is created for Alembic.
    NullPool prevents migration connections from being reused
    through a persistent connection pool.
    """

    database_url = get_migration_url()

    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,

        connect_args={
            "connect_timeout": 15,
        },
    )

    try:

        with connectable.connect() as connection:

            context.configure(
                connection=connection,
                target_metadata=target_metadata,

                compare_type=True,
                compare_server_default=True,

                transactional_ddl=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        connectable.dispose()


# ============================================================
# MIGRATION EXECUTION ROUTER
# ============================================================

if context.is_offline_mode():

    run_migrations_offline()

else:

    run_migrations_online()