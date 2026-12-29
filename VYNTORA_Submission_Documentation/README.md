# VYNTORA

**Multi-business operations management platform for small businesses**

VYNTORA is a Streamlit-based business management application designed around independent business workspaces. A verified user account can access more than one business, with operational records scoped to the selected workspace.

> Project status: demonstrable MVP. The checks listed below reflect the validation completed on 29 December 2026. This is not a claim of production certification.

## Core capabilities

- User authentication and business onboarding.
- Multiple business workspaces under one user account, with workspace switching.
- Industry-neutral product and variant catalogue, including flexible variant attributes.
- Inventory tracking and inventory history.
- Supplier management and purchase recording.
- Sales, returns, and exchanges.
- Expense recording.
- Reports covering business activity and inventory valuation.
- Weighted-average inventory costing with cost snapshots for purchase, sale, return, and exchange workflows.
- Separate presentation of tracked and estimated inventory cost where historical cost data is incomplete.
- Signed user/business tenant context and PostgreSQL row-level security (RLS) for operational tables.

## Technology

- Python
- Streamlit
- SQLAlchemy
- PostgreSQL (Neon-hosted database in the validated setup)
- Alembic database migrations
- Python `unittest` test suite

## Run locally

1. Create and activate a Python virtual environment.
2. Install dependencies from `requirements.txt`:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Configure the required environment variables in a local `.env` file. Use the project's existing environment-variable names and your own database credentials. Do not commit `.env` or share its contents.
4. Ensure the database is at the migration revision expected by the checked-out source. For the validated build, the current revision was `c7e81d4a9b20`.
5. Start the application:

   ```powershell
   streamlit run Dashboard.py
   ```

## Validation evidence

Validated on 29 December 2026:

- Python compilation completed successfully for `database`, `services`, `pages`, `ui`, `migrations/versions`, `tests`, and `Dashboard.py`.
- 27 automated unit tests passed: 11 catalogue tests, 10 financial-costing tests, and 6 signed-tenant-context tests.
- Alembic reported current revision `c7e81d4a9b20 (head)`.
- An invalid-signature RLS check using the `vyntora_app` role returned zero product rows for two tested business contexts.
- The owner manually checked legitimate access and workspace switching for both VASTRAYA and VYNTORA Test Store after the migration.
- The owner manually checked the main application pages and reported no UI errors.

These are focused validation checks, not a complete penetration test, full integration test suite, or independent security audit.

## Important configuration and security notes

- Keep `.env`, database URLs, passwords, SMTP credentials, and `VYNTORA_TENANT_SIGNING_SECRET` private.
- Do not commit secrets or database backup archives to the source repository.
- The signed tenant context depends on the application signing secret and the database migration at `c7e81d4a9b20`.
- Do not roll back `database/tenant.py` or remove the signing secret without coordinating the database policy changes.
- Keep database backups before schema/security migrations and periodically test restoration to a separate environment.

## Current limitations

- Fractional inventory quantities are not supported by the validated build; quantities are whole-number based.
- Password reset, employee invitation workflows, and configurable fine-grained employee permissions were not completed in the validated scope.
- Historical transactions created before cost snapshots may have unknown or estimated cost. Do not invent historical costs to make reports appear complete.
- The signed RLS checks completed so far cover a focused invalid-signature test on product records and manual valid-owner access checks. They do not establish that every attack path or every table is secure.
- A full restore drill, independent security review, production deployment hardening, monitoring, and operational support procedures remain outstanding.

## Suggested MVP demonstration

Use seeded/demo data or a dedicated test workspace. Do not expose private customer information or credentials in screenshots.

1. Sign in and show the dashboard.
2. Show the workspace selector and switch between two workspaces.
3. In each workspace, show that its own products and inventory appear.
4. Demonstrate a purchase and the inventory update using demo data.
5. Demonstrate a sale, then show the resulting inventory and sales history.
6. Show returns and exchanges using pre-created demo transactions.
7. Show expenses and the reports page.
8. Explain tracked versus estimated inventory costing.
9. Close with the multi-tenant architecture and the validation evidence in `TESTING.md`.

For a recorded demonstration, use a dedicated demo account and synthetic data. Do not display `.env`, database URLs, email addresses, or signing keys.
