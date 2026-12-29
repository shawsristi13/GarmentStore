"""Authenticated, signed tenant context for PostgreSQL row-level security.

The application database role can set PostgreSQL custom GUCs itself. Therefore,
``app.current_business_id`` alone is not an authorization boundary. This module
signs the authenticated user/business pair with a server-side HMAC secret. The
RLS function installed by the accompanying Alembic migration verifies that
signature using a key stored in a private table that ``vyntora_app`` cannot
read.

The signing secret must be configured as VYNTORA_TENANT_SIGNING_SECRET in the
local .env file and in the deployment's secret store. It must be the same
32-byte (64 hexadecimal character) value used when the migration is applied.
"""

from contextlib import contextmanager
from typing import Iterator
from uuid import UUID
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from database.db import SessionLocal, engine, get_setting
from services.session_context import (
    require_business_membership,
    SessionContextError,
)
from services.tenant_signing import sign_tenant_context


class TenantContextError(Exception):
    """Raised when a valid authenticated business context cannot be set."""


def _validate_business_id(business_id) -> UUID:
    if business_id is None:
        raise TenantContextError("A business context is required.")
    try:
        return UUID(str(business_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise TenantContextError("A valid business context is required.") from exc


def _load_signing_key() -> bytes:
    """Load the deployment secret without ever logging or returning it."""
    raw_secret = get_setting("VYNTORA_TENANT_SIGNING_SECRET")
    if not isinstance(raw_secret, str):
        raise TenantContextError(
            "Tenant signing is not configured. Set VYNTORA_TENANT_SIGNING_SECRET."
        )

    raw_secret = raw_secret.strip()
    if len(raw_secret) != 64:
        raise TenantContextError(
            "VYNTORA_TENANT_SIGNING_SECRET must contain 64 hexadecimal characters."
        )

    try:
        key = bytes.fromhex(raw_secret)
    except ValueError as exc:
        raise TenantContextError(
            "VYNTORA_TENANT_SIGNING_SECRET must be hexadecimal."
        ) from exc

    if len(key) != 32:
        raise TenantContextError(
            "VYNTORA_TENANT_SIGNING_SECRET must decode to exactly 32 bytes."
        )
    return key


def _authenticated_context(business_id: UUID) -> tuple[UUID, UUID, int, str]:
    """Revalidate the signed-in user's active membership before DB access."""
    try:
        membership = require_business_membership(business_id)
    except SessionContextError as exc:
        raise TenantContextError(
            "You do not have access to the selected business."
        ) from exc

    authenticated_business_id = UUID(str(membership.business.id))
    authenticated_user_id = UUID(str(membership.user.id))

    if authenticated_business_id != business_id:
        raise TenantContextError("Business access validation failed.")

    issued_at_ms = int(time.time() * 1000)
    try:
        signature = sign_tenant_context(
            authenticated_user_id,
            authenticated_business_id,
            issued_at_ms,
            _load_signing_key(),
        )
    except ValueError as exc:
        raise TenantContextError("Tenant context signing failed.") from exc
    return (
        authenticated_business_id,
        authenticated_user_id,
        issued_at_ms,
        signature,
    )


def _set_business_context(
    connection,
    business_id: UUID,
    user_id: UUID,
    issued_at_ms: int,
    signature: str,
) -> None:
    """Set all signed context fields transaction-locally."""
    connection.execute(
        text(
            """
            SELECT
                set_config('app.current_business_id', :business_id, true),
                set_config('app.current_user_id', :user_id, true),
                set_config('app.context_issued_at', :issued_at, true),
                set_config('app.context_signature', :signature, true)
            """
        ),
        {
            "business_id": str(business_id),
            "user_id": str(user_id),
            "issued_at": str(issued_at_ms),
            "signature": signature,
        },
    )


def _establish_context(connection, context: tuple[UUID, UUID, int, str]) -> None:
    authenticated_business_id, user_id, issued_at_ms, signature = context
    _set_business_context(
        connection,
        authenticated_business_id,
        user_id,
        issued_at_ms,
        signature,
    )


@contextmanager
def business_session(business_id) -> Iterator[Session]:
    """Open a transaction scoped to the signed-in user's active membership."""
    validated_business_id = _validate_business_id(business_id)
    authenticated_context = _authenticated_context(validated_business_id)

    with SessionLocal() as session:
        with session.begin():
            _establish_context(session, authenticated_context)
            yield session


@contextmanager
def business_connection(business_id):
    """Open a raw SQL transaction scoped to the signed-in user's membership."""
    validated_business_id = _validate_business_id(business_id)
    authenticated_context = _authenticated_context(validated_business_id)

    with engine.begin() as connection:
        _establish_context(connection, authenticated_context)
        yield connection
