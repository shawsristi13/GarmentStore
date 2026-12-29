# VYNTORA — Release and Submission Checklist

## Before packaging

- [ ] Confirm `streamlit run Dashboard.py` starts successfully.
- [ ] Confirm the intended demo user can sign in.
- [ ] Confirm both demo workspaces show the correct records.
- [ ] Confirm Products, Inventory, Suppliers, Purchases, Sales, Returns, Exchanges, Expenses, and Reports load.
- [ ] Capture clean screenshots of Dashboard, workspace switcher, Products, Inventory, Sales, and Reports.
- [ ] Use synthetic/demo data in screenshots; remove personal or customer information.
- [ ] Re-run compilation and the 27-test suite.
- [ ] Confirm `python -m alembic current` reports `c7e81d4a9b20 (head)`.
- [ ] Keep a fresh database backup outside the source ZIP.
- [ ] Test restoring a backup to a separate database before claiming recoverability.

## Source package hygiene

Exclude:

- `.env` and every `.env.*` file
- `secrets.toml`
- `.venv/`
- `.git/` (unless intentionally submitting repository history)
- database dumps and backup archives
- local SQLite files and runtime logs
- customer data, credentials, and private email configuration

Include:

- application source
- `requirements.txt`
- Alembic configuration and migrations
- automated tests
- `README.md`
- architecture and testing documentation

## Claims to avoid

Do not describe the MVP as fully production-ready, penetration-tested, independently audited, or disaster-recovery tested. Do not claim fractional quantities, password reset, employee invitations, or custom fine-grained permissions are implemented unless those features have since been completed and tested.
