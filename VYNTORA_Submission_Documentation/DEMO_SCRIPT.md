# VYNTORA — 5–7 Minute MVP Demonstration

## Before the demonstration

- Start the application with `streamlit run Dashboard.py`.
- Use a dedicated demo account and synthetic records.
- Confirm both demo workspaces contain only data safe to show.
- Close terminals or editors that display `.env`, database credentials, or secrets.

## Demonstration flow

### 1. Product purpose (30 seconds)

“VYNTORA is a multi-business operations management platform. A user can manage separate business workspaces from one account, while each workspace maintains its own operational records.”

### 2. Authentication and workspaces (45 seconds)

Sign in and show the selected workspace. Switch between VASTRAYA and VYNTORA Test Store. Explain that workspace membership determines which business data the user can access.

### 3. Catalogue and inventory (60 seconds)

Open Products and show an industry-neutral product with its variant attributes. Open Inventory and Inventory History to show stock visibility and movement history.

### 4. Purchasing and sales (90 seconds)

Show a pre-recorded purchase and the corresponding stock update. Show a sale and its sales record. Use existing demo transactions rather than creating unplanned live transactions during judging.

### 5. Returns and exchanges (60 seconds)

Show a completed return and exchange. Explain that the workflows update inventory and preserve transaction history.

### 6. Expenses and reports (60 seconds)

Open Expenses and Reports. Explain net revenue and the distinction between tracked and estimated inventory cost. Note that older transactions may have incomplete historical cost data.

### 7. Technical differentiation (60 seconds)

Explain the one-user/multiple-workspace model, SQLAlchemy/PostgreSQL architecture, Alembic migrations, weighted-average inventory costing, and signed tenant context with RLS.

### 8. Validation and honest limitations (30 seconds)

State that 27 unit tests passed, the current migration is `c7e81d4a9b20`, and the invalid-signature product-access test returned zero rows for two tested business contexts. Clearly state that a full independent security audit and complete restore drill remain outstanding.
