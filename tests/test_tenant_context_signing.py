import unittest
from uuid import UUID

from services.tenant_signing import (
    canonical_tenant_payload,
    sign_tenant_context,
)


class SignedTenantContextTests(unittest.TestCase):
    def setUp(self):
        self.user_id = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.business_id = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
        self.key = bytes.fromhex("11" * 32)
        self.issued_at_ms = 1798549200000

    def test_payload_is_canonical_and_stable(self):
        self.assertEqual(
            canonical_tenant_payload(self.user_id, self.business_id, self.issued_at_ms),
            b"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa|"
            b"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb|1798549200000",
        )

    def test_signature_is_deterministic(self):
        first = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms, self.key
        )
        second = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms, self.key
        )
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    def test_signature_changes_when_business_changes(self):
        signature = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms, self.key
        )
        other_business = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        other_signature = sign_tenant_context(
            self.user_id, other_business, self.issued_at_ms, self.key
        )
        self.assertNotEqual(signature, other_signature)

    def test_signature_changes_when_user_changes(self):
        signature = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms, self.key
        )
        other_user = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
        other_signature = sign_tenant_context(
            other_user, self.business_id, self.issued_at_ms, self.key
        )
        self.assertNotEqual(signature, other_signature)

    def test_signature_changes_when_timestamp_changes(self):
        signature = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms, self.key
        )
        other_signature = sign_tenant_context(
            self.user_id, self.business_id, self.issued_at_ms + 1, self.key
        )
        self.assertNotEqual(signature, other_signature)

    def test_invalid_key_length_is_rejected(self):
        with self.assertRaises(ValueError):
            sign_tenant_context(
                self.user_id, self.business_id, self.issued_at_ms, b"short"
            )


if __name__ == "__main__":
    unittest.main()
