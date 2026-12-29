VYNTORA FINANCIAL ENGINE V1 — WEIGHTED-AVERAGE COSTING
======================================================

SCOPE
-----
This patch adds a first inventory-costing layer and reconciled financial
performance reporting to the current VYNTORA codebase.

Implemented:
- Moving weighted-average cost per product variant.
- Four-decimal unit-cost precision and two-decimal extended COGS amounts.
- Purchase receipts blend new invoice unit cost with the current on-hand
  average cost, using row locks already present in the purchase service.
- Each new sale stores an immutable unit-cost snapshot and COGS amount.
- A restocked return reverses the original sale COGS and blends the returned
  units back into inventory at their original sale-time cost.
- Exchanges reverse the original item's COGS and add the replacement item's
  COGS; original and replacement costs are stored on the exchange item.
- Manual stock increases without purchase cost evidence mark the affected
  variant's cost basis unknown instead of fabricating a valuation.
- Reports calculate net recorded revenue, net COGS, gross profit and
  operating profit only when every COGS component in the selected period has
  a cost snapshot. Estimated opening costs are clearly marked as estimated.
- Inventory valuation uses the moving weighted-average cost and reports
  estimated/unknown-cost variant counts.

HISTORICAL-DATA HANDLING
-----------------------
The migration does NOT invent historical sale, return or exchange COGS.
Existing sale/return/exchange rows receive NULL cost snapshots and status
'unknown'. Reports therefore suppress gross/operating profit when the chosen
period includes such rows that affect COGS.

For current on-hand inventory only, the migration initializes average_cost
from each variant's existing purchase_price and marks it 'estimated'. This is
an estimate, not a reconstructed historical weighted average. New sales using
that stock are marked estimated. Once stock reaches zero, the next recorded
purchase establishes a tracked cost basis. Manual stock additions without a
recorded cost mark the variant cost basis unknown.

BACKUP REQUIREMENT
------------------
Before installing, verify that a current source backup and Neon custom-format
PostgreSQL dump exist. The user's previously generated pre-catalog backup may
be used only if it is still the current database state and no transactions
have been added since that dump. Otherwise create a fresh backup first.

INSTALLATION
------------
1. Stop Streamlit with Ctrl+C.
2. Extract this patch into the project root, preserving the folder structure.
3. Replace the listed files. Do not replace .env, Streamlit secrets, backups,
   or unrelated application files.
4. Run local syntax and pure-function tests:

   python -m compileall -q database services pages migrations/versions
   python -m unittest tests.test_financial_costing -v
   python -m unittest tests.test_catalog_attributes -v

5. Confirm current migration revision is d2f6a19c8b42:

   python -m alembic current

6. Only after confirming the revision and backups, apply the migration using
   the dedicated migration role and the project's existing endpoint guard:

   python -m alembic upgrade head

7. Verify the new revision:

   python -m alembic current

   Expected: f4c8a1d93b72 (head)

8. Restart the application:

   python -m streamlit run app.py

MIGRATION SAFETY
----------------
The migration refuses to run unless the connection is the configured VYNTORA
migration database, database garment_store, role neondb_owner, and the exact
Neon endpoint already used by the project's existing migration safety checks.
It adds columns only; it does not delete products, transactions, users,
businesses, memberships, or inventory movement rows.

TESTING STATUS
--------------
Verified in the patch build environment:
- Python compilation passed for modified modules and migration.
- 10 weighted-average costing unit tests passed.
- 11 existing catalog attribute unit tests passed.

Not verified in this patch build environment:
- Live PostgreSQL migration execution.
- End-to-end Neon purchase/sale/return/exchange transactions after migration.
- Full Streamlit UI runtime. These require running inside the user's project
  environment against the user's database.

IMPORTANT LIMITATIONS
--------------------
- Existing historical transactions are intentionally not backfilled with
  fabricated COGS.
- The report's revenue calculation is a transaction-based operational
  reconciliation, not a full general ledger or statutory accounting system.
- This does not yet implement tax ledgers, receivables/payables, payment
  settlement reconciliation, journal entries, fiscal periods, or audit-grade
  accounting exports.
- Quantity columns are still integer-based. Fractional units such as 0.5 kg
  or 1.25 litres are not implemented by this patch.
- Service/non-stock billing is not implemented by this patch.
