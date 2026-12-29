VYNTORA REPORTING CLARITY PATCH — INVENTORY COST VALUATION

Purpose
-------
Separates tracked and estimated on-hand inventory cost values in Reports.
The previous dashboard label "Known Stock Cost Value" combined both tracked
and estimated values, which could be read as fully verified cost.

Files to replace
----------------
1. services/reports.py
2. pages/10_Reports.py

No database migration is required. This is a reporting/UI-only patch.
No transactions or inventory values are changed.

Expected values for the VYNTORA Test Store data checked on 2026-12-29
--------------------------------------------------------------------
Tracked inventory cost:   INR 2,200.00
Estimated inventory cost: INR 63,850.00
Total valued inventory:   INR 66,050.00
Inventory with unknown cost: 0 in-stock variants

Installation
------------
1. Stop the Streamlit app (Ctrl+C in its terminal).
2. Back up the existing files:
   - pages/10_Reports.py
   - services/reports.py
3. Extract this ZIP into the project root, preserving folder paths, and
   replace the two files when prompted.
4. Restart the app with the same command you normally use.
5. Open the VYNTORA Test Store Reports page.

Expected UI
-----------
The Inventory Report should show separate metrics for:
- Tracked Inventory Cost
- Estimated Inventory Cost
- Total Valued Inventory Cost

The explanatory text should clearly state that the total combines tracked
and estimated values, excludes unknown-cost inventory, and is not profit.

Safety
------
This patch does not change products, stock quantities, purchases, sales,
returns, exchanges, financial snapshots, database schema, or migration state.
