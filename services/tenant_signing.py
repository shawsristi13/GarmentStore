"""Pure HMAC helpers shared by the application and tenant-context unit tests."""

import hashlib
import hmac
from uuid import UUID


def canonical_tenant_payload(user_id, business_id, issued_at_ms: int) -> bytes:
    """Return the canonical bytes verified by PostgreSQL."""
    user_uuid = UUID(str(user_id))
    business_uuid = UUID(str(business_id))
    issued_at = int(issued_at_ms)
    return f"{user_uuid}|{business_uuid}|{issued_at}".encode("utf-8")


def sign_tenant_context(user_id, business_id, issued_at_ms: int, key: bytes) -> str:
    """Create a SHA-256 HMAC for one user/business/timestamp tuple."""
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("The tenant signing key must be exactly 32 bytes.")
    payload = canonical_tenant_payload(user_id, business_id, issued_at_ms)
    return hmac.new(key, payload, hashlib.sha256).hexdigest()
