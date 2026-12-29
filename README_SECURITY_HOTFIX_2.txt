VYNTORA SECURITY HOTFIX 2
=========================

Files in this patch
-------------------
pages/4_Suppliers.py
pages/3_Inventory_History.py

Changes
-------
1. Supplier read helpers now validate active membership before opening a
   tenant-scoped database connection.
2. Supplier create, edit, and activate/deactivate helpers now independently
   enforce owner/manager authorization. Hiding controls in the UI is no longer
   the only restriction.
3. Inventory-history loading now validates membership inside the data helper,
   in addition to the page-level guard.
4. No database migration is included. No existing rows or transactions are
   modified.

Install
-------
Extract this ZIP into the VYNTORA project root and allow the two files under
pages/ to be replaced. Do not run SQL or Alembic for this patch.

Validation
----------
Run:
    python -m compileall -q pages
    python -m unittest discover -s tests -v

Security scope
--------------
This is additional application-layer authorization. It does not change the
PostgreSQL RLS trust model: the shared application role can still set
app.current_business_id if it can execute arbitrary SQL. Do not claim
production-grade database-enforced tenant isolation based on this patch.
