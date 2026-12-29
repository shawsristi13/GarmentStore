# VYNTORA — Testing and Validation Record

**Validation date:** 29 December 2026

## Automated checks

| Check | Result |
|---|---:|
| Python compilation | Passed |
| Catalogue unit tests | 11 / 11 passed |
| Financial costing unit tests | 10 / 10 passed |
| Signed tenant-context unit tests | 6 / 6 passed |
| Total unit tests | 27 / 27 passed |
| Alembic current revision | `c7e81d4a9b20 (head)` |

Commands used:

```powershell
python -m compileall -q database services pages ui migrations/versions tests Dashboard.py
python -m unittest discover -s tests -v
python -m alembic current
```

## Negative RLS check

The test connected using the `vyntora_app` database role and deliberately supplied an invalid signature for two active business contexts. The products query returned zero visible product rows for both contexts.

Result: **Passed for the tested product-query scenario.**

This test does not prove every operational table, SQL operation, identity-table path, or possible attack vector is secure.

## Manual UI checks reported by the owner

- Main application pages opened without reported UI errors.
- Workspace switching worked.
- Existing business data remained accessible in both VASTRAYA and VYNTORA Test Store after the signed RLS migration.
- Products, inventory, sales, reports, and other operational screens were checked.

## Backup evidence

A pre-migration PostgreSQL custom-format backup was created on 29 December 2026:

`VYNTORA_Pre_Signed_RLS_20261229_184022.dump`

Reported size: 106,929 bytes. `pg_restore --list` succeeded and showed 19 `TABLE DATA` entries. This checks archive readability/listing; it is not a full restore drill.

## Not yet proven

- Full restore into a separate PostgreSQL database.
- Independent penetration test or third-party security audit.
- Exhaustive negative tests across every RLS-protected table and every read/write operation.
- Automated browser end-to-end tests.
- Concurrent load, performance, and failure-recovery testing.
- Complete role-matrix tests for owner, manager, and staff.
