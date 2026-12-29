# VYNTORA — Architecture Overview

## High-level structure

```mermaid
flowchart TD
    U[Business owner / authorised user] --> UI[Streamlit UI\nDashboard.py and pages]
    UI --> AUTH[Authentication and session context]
    AUTH --> MEMBERSHIP[User and business membership validation]
    UI --> SVC[Business services\nCatalogue, inventory, purchases, sales, returns, exchanges, expenses, reports]
    MEMBERSHIP --> SIGN[Signed user/business tenant context]
    SVC --> SIGN
    SIGN --> ORM[SQLAlchemy data-access layer]
    ORM --> DB[(Neon PostgreSQL)]
    DB --> RLS[PostgreSQL row-level security\nvalidates signed tenant context]
    RLS --> DATA[(Business-scoped operational records)]
```

## Main layers

### Presentation

`Dashboard.py` is the Streamlit entry point. The `pages/` directory contains the business screens for products, inventory, inventory history, suppliers, purchases, sales, returns, exchanges, expenses, and reports. Authentication UI is in `ui/`.

### Authentication and workspace context

A user signs in and selects an active business workspace. The application checks that the authenticated user has an active membership in that business. The selected user/business context is signed before operational database access.

### Services

The `services/` layer contains business operations and validation for catalogue management, inventory, purchasing, sales, returns, exchanges, expenses, reporting, login, registration, and tenant-context signing.

### Persistence and isolation

SQLAlchemy connects to PostgreSQL. Alembic manages schema evolution. Operational tables use PostgreSQL row-level security policies. The signed context is intended to prevent a caller from gaining cross-business access merely by changing a tenant identifier setting.

## Tenancy model

- One user account can be associated with multiple businesses.
- A business is a workspace and owns its operational records.
- A membership associates a user with a business and a role.
- The active workspace determines the operational data scope.

## Data-flow summary

1. User authenticates.
2. Application resolves the user's active business membership.
3. User selects a workspace.
4. The application creates a signed user/business context for the database transaction.
5. PostgreSQL RLS checks the signed context before returning or accepting business-scoped operational rows.

## Architecture boundary

The diagram describes the validated MVP architecture, not a formal threat model. Production use still requires a broader review of identity-table privileges, session handling, secret rotation, application-server security, database backup/restore, and all table-level authorization paths.
