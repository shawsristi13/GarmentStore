
from contextlib import contextmanager
from typing import Iterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from database.db import SessionLocal, engine


class TenantContextError(Exception):
    """Raised when a valid business database context cannot be established."""


def _validate_business_id(business_id) -> UUID:
    """
    Validate and normalize a business UUID.
    """

    if business_id is None:
        raise TenantContextError(
            "A business context is required."
        )

    try:
        return UUID(str(business_id))

    except (ValueError, TypeError, AttributeError):
        raise TenantContextError(
            "A valid business context is required."
        )


def _set_business_context(connection, business_id: UUID) -> None:
    """
    Set the PostgreSQL tenant identifier for the current transaction.

    The third argument to set_config is true, making the setting
    transaction-local rather than persistent across pooled connections.
    """

    connection.execute(
        text("""
            SELECT set_config(
                'app.current_business_id',
                :business_id,
                true
            )
        """),
        {
            "business_id": str(business_id),
        },
    )


@contextmanager
def business_session(business_id) -> Iterator[Session]:
    """
    Provide a tenant-aware SQLAlchemy session.

    Automatically commits on success and rolls back on failure.
    The tenant context exists only within this transaction.
    """

    validated_business_id = _validate_business_id(
        business_id
    )

    with SessionLocal() as session:

        with session.begin():

            _set_business_context(
                session,
                validated_business_id,
            )

            yield session


@contextmanager
def business_connection(business_id):
    """
    Provide a tenant-aware SQLAlchemy connection.

    Intended for raw SQL operations.

    Automatically commits on success and rolls back on failure.
    """

    validated_business_id = _validate_business_id(
        business_id
    )

    with engine.begin() as connection:

        _set_business_context(
            connection,
            validated_business_id,
        )

        yield connection
