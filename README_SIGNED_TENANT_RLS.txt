VYNTORA — SIGNED TENANT CONTEXT / RLS HARDENING PATCH
====================================================

PURPOSE
-------
The current RLS policies trust app.current_business_id. The shared
vyntora_app database role can set that custom PostgreSQL setting itself.
Therefore, the GUC-only policy does not stop someone who can execute arbitrary
SQL as vyntora_app from choosing another business ID.

This patch changes that design. Every business_session/business_connection
transaction must now carry a short-lived HMAC-signed tuple:
    authenticated user UUID | selected business UUID | issued-at milliseconds

The HMAC secret is stored twice:
  1. In the app's private .env / deployment secret store.
  2. In app_private.tenant_context_secrets, a database table that
     vyntora_app cannot SELECT.

A SECURITY DEFINER verifier checks the signature AND rechecks that the user
is active/verified, the business is active/trial, and the membership is active.
Operational RLS policies call that verifier. Merely changing custom GUC values
will no longer create a valid tenant context.

IMPORTANT SECURITY SCOPE
-----------------------
This is a meaningful improvement against arbitrary SQL executed only with the
shared application database role, provided the signing secret stays private.
It is not a substitute for a full external security audit. Compromise of the
application server or its signing secret can still defeat this design. The
identity tables (users, businesses, business_memberships, and verification
tokens) are not being redesigned by this patch. Never describe the whole SaaS
as production-certified based on this change alone.

FILES
-----
database/tenant.py
    Requires a logged-in Streamlit user and active membership. It sets the
    business, user, timestamp, and HMAC transaction-locally.

migrations/versions/c7e81d4a9b20_add_signed_tenant_context_rls.py
    Creates the protected secret table and verifier function, then replaces
    the existing GUC-only policy on the 13 operational tables.

tests/test_tenant_context_signing.py
    Unit tests for canonical payload construction and HMAC binding.

BEFORE INSTALLING — REQUIRED BACKUP
-----------------------------------
1. Take a fresh custom-format pg_dump using the normal migration/backup
   procedure. Confirm pg_restore --list succeeds.
2. Keep the backup outside the project folder.
3. Do not proceed if the backup fails.

CONFIGURE THE SIGNING SECRET
----------------------------
Generate exactly one 32-byte random secret (64 hex characters) in PowerShell:

    $secret = python -c "import secrets; print(secrets.token_hex(32))"
    Add-Content -Path .env -Value "`nVYNTORA_TENANT_SIGNING_SECRET=$secret"

Do not paste the secret into chat, screenshots, source code, Git, or the ZIP.
Do not generate a new secret if one is already configured. Preserve it for
future deployments and backups. Add the exact same value to the deployment
secret store before deploying this code (Streamlit secrets key:
VYNTORA_TENANT_SIGNING_SECRET).

INSTALL
-------
1. Extract this patch into the GarmentStorePython project root, preserving
   folders and replacing database/tenant.py.
2. Confirm the migration file is at:
   migrations/versions/c7e81d4a9b20_add_signed_tenant_context_rls.py
3. Run syntax/unit checks first:

       python -m compileall -q database migrations/versions tests
       python -m unittest discover -s tests -v

4. Confirm .env contains both existing migration/app settings and the new
   signing-secret key. Never display or share the values.
5. Run the Alembic migration against the already-configured migration-test
   branch only:

       alembic upgrade head
       alembic current

   The existing migrations/env.py restricts this connection to the configured
   VYNTORA migration-test endpoint, database and migration role.
6. Start the app:

       streamlit run app.py

   Log in, open each business page, switch between the existing workspaces,
   and verify all existing records still display. Do not create/delete QA
   transactions during this check.

FAIL-CLOSED BEHAVIOUR
--------------------
If the secret is missing/wrong, or the migration is not applied, tenant
queries will be denied or the application will stop with a clear context
configuration error. Do not revert only database/tenant.py after applying the
migration; the signed policies require the signed context. Keep the exact key.

DATABASE-SIDE NEGATIVE TEST
---------------------------
After migration, connect as vyntora_app with a plain SQL client (not through
business_session/business_connection) and run this inside a transaction,
substituting an existing business UUID:

    BEGIN;
    SELECT set_config('app.current_business_id', '<EXISTING_BUSINESS_UUID>', true);
    SELECT set_config('app.current_user_id', '<ANY_USER_UUID>', true);
    SELECT set_config(
        'app.context_issued_at',
        floor(extract(epoch FROM now()) * 1000)::bigint::text,
        true
    );
    SELECT set_config('app.context_signature', repeat('0', 64), true);
    SELECT count(*) FROM public.products
     WHERE business_id = '<EXISTING_BUSINESS_UUID>'::uuid;
    ROLLBACK;

Expected result: zero visible rows. The invalid signature must not expose data.
Then verify normal app reads work under an authenticated active membership.

NON-APP MAINTENANCE SCRIPTS
---------------------------
The business_session/business_connection helpers now require an authenticated
Streamlit user. Older root-level diagnostic scripts that call these helpers
without an interactive user session are not application tests; they may stop
working and should use a separately designed DBA-only maintenance workflow.
Do not weaken the signed context to make such scripts pass.

ROLLBACK
--------
There is intentionally no automatic downgrade. A downgrade would restore the
known-vulnerable GUC-only policy. If a migration issue occurs, stop and inspect
the migration transaction/status before making any manual database changes.
