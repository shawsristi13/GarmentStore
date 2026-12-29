"""Protect tenant RLS policies with a signed user/business context.

The same 32-byte HMAC key must be supplied to the migration process and to the
application as VYNTORA_TENANT_SIGNING_SECRET. The key is stored in a private
schema that the application role cannot read. The application role can only
execute the verifier function through RLS policy evaluation.
"""

from __future__ import annotations

import os
import re

from alembic import op
from sqlalchemy import text


revision = "c7e81d4a9b20"
down_revision = "f4c8a1d93b72"
branch_labels = None
depends_on = None


OPERATIONAL_TABLES = (
    "exchange_items",
    "exchanges",
    "expenses",
    "inventory_movements",
    "product_variants",
    "products",
    "purchase_items",
    "purchases",
    "sale_items",
    "sales",
    "sales_return_items",
    "sales_returns",
    "suppliers",
)


FUNCTION_SQL = r"""
CREATE OR REPLACE FUNCTION app_private.verify_tenant_context(
    p_row_business_id uuid
)
RETURNS boolean
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app_private, public
AS $function$
DECLARE
    v_context_business_id uuid;
    v_context_user_id uuid;
    v_issued_at_ms bigint;
    v_now_ms bigint;
    v_signature text;
    v_secret bytea;
    v_payload text;
    v_expected_signature bytea;
BEGIN
    v_context_business_id := NULLIF(
        pg_catalog.current_setting('app.current_business_id', true), ''
    )::uuid;
    v_context_user_id := NULLIF(
        pg_catalog.current_setting('app.current_user_id', true), ''
    )::uuid;
    v_issued_at_ms := NULLIF(
        pg_catalog.current_setting('app.context_issued_at', true), ''
    )::bigint;
    v_signature := NULLIF(
        pg_catalog.current_setting('app.context_signature', true), ''
    );

    IF p_row_business_id IS NULL
       OR v_context_business_id IS NULL
       OR v_context_user_id IS NULL
       OR v_issued_at_ms IS NULL
       OR v_signature IS NULL THEN
        RETURN false;
    END IF;

    IF p_row_business_id IS DISTINCT FROM v_context_business_id THEN
        RETURN false;
    END IF;

    IF v_signature !~ '^[0-9a-f]{64}$' THEN
        RETURN false;
    END IF;

    v_now_ms := floor(
        extract(epoch FROM statement_timestamp()) * 1000
    )::bigint;

    -- Context tokens are short-lived. They are generated immediately before
    -- a transaction starts and remain fixed for that transaction.
    IF v_issued_at_ms < v_now_ms - 300000
       OR v_issued_at_ms > v_now_ms + 30000 THEN
        RETURN false;
    END IF;

    SELECT secret_key
      INTO v_secret
      FROM app_private.tenant_context_secrets
     WHERE singleton = true;

    IF v_secret IS NULL THEN
        RETURN false;
    END IF;

    v_payload := v_context_user_id::text || '|'
              || v_context_business_id::text || '|'
              || v_issued_at_ms::text;

    v_expected_signature := public.hmac(
        pg_catalog.convert_to(v_payload, 'UTF8'),
        v_secret,
        'sha256'
    );

    IF v_expected_signature IS DISTINCT FROM pg_catalog.decode(v_signature, 'hex') THEN
        RETURN false;
    END IF;

    -- A valid signature is not enough by itself: membership must still be
    -- active, the account verified/active, and the business usable.
    RETURN EXISTS (
        SELECT 1
          FROM public.business_memberships AS membership
          JOIN public.businesses AS business
            ON business.id = membership.business_id
          JOIN public.users AS app_user
            ON app_user.id = membership.user_id
         WHERE membership.user_id = v_context_user_id
           AND membership.business_id = v_context_business_id
           AND membership.status = 'active'
           AND business.status IN ('active', 'trial')
           AND app_user.is_active IS TRUE
           AND app_user.email_verified_at IS NOT NULL
    );
EXCEPTION
    WHEN OTHERS THEN
        -- Fail closed for malformed settings, missing secrets, or verifier errors.
        RETURN false;
END;
$function$;
"""


def upgrade() -> None:
    raw_secret = os.getenv("VYNTORA_TENANT_SIGNING_SECRET", "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", raw_secret):
        raise RuntimeError(
            "Set VYNTORA_TENANT_SIGNING_SECRET to a 64-character hex secret "
            "before running this migration."
        )

    bind = op.get_bind()

    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public")
    op.execute(
        """
        DO $check$
        DECLARE extension_schema text;
        BEGIN
            SELECT namespace.nspname
              INTO extension_schema
              FROM pg_catalog.pg_extension AS extension
              JOIN pg_catalog.pg_namespace AS namespace
                ON namespace.oid = extension.extnamespace
             WHERE extension.extname = 'pgcrypto';
            IF extension_schema IS DISTINCT FROM 'public' THEN
                RAISE EXCEPTION
                    'pgcrypto must be installed in the public schema for VYNTORA signed RLS';
            END IF;
        END;
        $check$;
        """
    )

    op.execute(
        "CREATE SCHEMA IF NOT EXISTS app_private AUTHORIZATION neondb_owner"
    )
    op.execute(
        "REVOKE ALL ON SCHEMA app_private FROM PUBLIC"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS app_private.tenant_context_secrets (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton IS TRUE),
            secret_key bytea NOT NULL,
            created_at timestamptz NOT NULL DEFAULT pg_catalog.now()
        )
        """
    )
    op.execute(
        "ALTER TABLE app_private.tenant_context_secrets OWNER TO neondb_owner"
    )

    bind.execute(
        text(
            """
            INSERT INTO app_private.tenant_context_secrets (singleton, secret_key)
            VALUES (true, pg_catalog.decode(:secret_hex, 'hex'))
            ON CONFLICT (singleton) DO NOTHING
            """
        ),
        {"secret_hex": raw_secret.lower()},
    )

    stored_secret = bind.execute(
        text(
            """
            SELECT pg_catalog.encode(secret_key, 'hex')
            FROM app_private.tenant_context_secrets
            WHERE singleton = true
            """
        )
    ).scalar_one_or_none()
    if stored_secret != raw_secret.lower():
        raise RuntimeError(
            "The database already has a different tenant signing key. "
            "Do not replace it automatically; resolve key configuration first."
        )

    op.execute(FUNCTION_SQL)
    op.execute(
        "ALTER FUNCTION app_private.verify_tenant_context(uuid) OWNER TO neondb_owner"
    )
    op.execute(
        "REVOKE ALL ON ALL TABLES IN SCHEMA app_private FROM PUBLIC, vyntora_app"
    )
    op.execute(
        "REVOKE ALL ON TABLE app_private.tenant_context_secrets FROM PUBLIC, vyntora_app"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION app_private.verify_tenant_context(uuid) FROM PUBLIC"
    )
    op.execute(
        "GRANT USAGE ON SCHEMA app_private TO vyntora_app"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION app_private.verify_tenant_context(uuid) TO vyntora_app"
    )

    # Replace the existing GUC-only policy on each operational table.
    # Tables are from the verified live-schema audit and each has business_id.
    for table_name in OPERATIONAL_TABLES:
        op.execute(
            f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY'
        )
        op.execute(
            f'ALTER TABLE public."{table_name}" FORCE ROW LEVEL SECURITY'
        )
        op.execute(
            f'DROP POLICY IF EXISTS vyntora_tenant_isolation ON public."{table_name}"'
        )
        op.execute(
            f'''
            CREATE POLICY vyntora_tenant_isolation
            ON public."{table_name}"
            FOR ALL
            TO vyntora_app
            USING (app_private.verify_tenant_context(business_id))
            WITH CHECK (app_private.verify_tenant_context(business_id))
            '''
        )


def downgrade() -> None:
    # Deliberately do not restore the vulnerable GUC-only policies or remove
    # the secret automatically. A rollback must be an explicit DBA decision.
    raise RuntimeError(
        "This security migration has no automatic downgrade. "
        "Do not revert to GUC-only tenant policies."
    )
