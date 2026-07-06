# XPense UI Migration Route Ledger

This frontend keeps Django as the source of truth while the UI is migrated route by route. Native Next.js routes render React screens. Compatibility routes are deliberately proxied to Django through App Router route handlers so existing links, forms, uploads, downloads, exports, sessions, and CSRF behavior continue to work until the route is fully migrated.

## Native Next.js Routes

- `/` - sign in
- `/register/` - account creation
- `/tracker/dashboard/` - personal dashboard read view

## Django Compatibility Routes Preserved Through Next.js

These routes are covered by the explicit legacy proxy route handlers under `src/app/(django-proxy)`.

### Profile And Teams

- `/logout/`
- `/edit-profile/`
- `/delete-profile/`
- `/change-password/`
- `/create/`
- `/join/`
- `/team/list/`
- `/team/edit/<team_code>/`
- `/team/remove/<team_code>/<pk>/`
- `/team/delete/<team_code>/`

### Personal Finance

- `/tracker/add-transaction/`
- `/tracker/edit-transaction/<transaction_hash>/`
- `/tracker/delete-transaction/<transaction_hash>/`
- `/tracker/add_contribution/<transaction_hash>/`
- `/tracker/exclude-contribution/<pk>/`
- `/tracker/get-team-members/<pk>/`
- `/tracker/balance_data/`
- `/tracker/get-graph-data/`
- `/tracker/monthly-report/`
- `/tracker/category-report/`
- `/tracker/export-transactions/<interval>/`
- `/tracker/integrated-position/`

### Subscriptions And Goals

- `/tracker/create-subscriptions/`
- `/tracker/subscriptions/`
- `/tracker/edit-subscription/<subscription_id>/`
- `/tracker/subscriptions/delete/<subscription_id>/`
- `/tracker/renew-subscription/<pk>/`
- `/tracker/cancel-subscription/<pk>/`
- `/tracker/goals-progress/`
- `/tracker/goals-create/`
- `/tracker/goals-edit/<pk>/`
- `/tracker/goals-delete/<pk>/`

### Team Workflows

- `/tracker/team-details/<team_code>/`
- `/tracker/team-details/<team_code>/settle/`
- `/tracker/team-details/<team_code>/settle/<settlement_id>/confirm/`
- `/tracker/notifications/`

### Company Core

- `/tracker/company/`
- `/tracker/company/setup/`
- `/tracker/company/settings/taxes/`
- `/tracker/company/export/<year>/<month>/`
- `/tracker/company/activities/`
- `/tracker/company/scheduled/`

### Company Members And Managed Records

- `/tracker/company/members/`
- `/tracker/company/members/add/`
- `/tracker/company/members/<pk>/`
- `/tracker/company/members/<pk>/edit/`
- `/tracker/company/members/<pk>/delete/`
- `/tracker/company/bank-accounts/`
- `/tracker/company/bank-accounts/add/`
- `/tracker/company/bank-accounts/<pk>/`
- `/tracker/company/bank-accounts/<pk>/edit/`
- `/tracker/company/bank-accounts/<pk>/delete/`
- `/tracker/company/counterparties/`
- `/tracker/company/counterparties/add/`
- `/tracker/company/counterparties/<pk>/`
- `/tracker/company/counterparties/<pk>/edit/`
- `/tracker/company/counterparties/<pk>/delete/`
- `/tracker/company/employees/`
- `/tracker/company/employees/add/`
- `/tracker/company/employees/<pk>/`
- `/tracker/company/employees/<pk>/edit/`
- `/tracker/company/employees/<pk>/delete/`
- `/tracker/company/vehicles/`
- `/tracker/company/vehicles/add/`
- `/tracker/company/vehicles/<pk>/`
- `/tracker/company/vehicles/<pk>/edit/`
- `/tracker/company/vehicles/<pk>/delete/`

### Company Documents, Records, Reports, And Tools

- `/tracker/company/documents/`
- `/tracker/company/documents/add/`
- `/tracker/company/documents/<pk>/`
- `/tracker/company/documents/<pk>/link/`
- `/tracker/company/documents/<pk>/download/`
- `/tracker/company/documents/<pk>/edit/`
- `/tracker/company/documents/<pk>/delete/`
- `/tracker/company/records/`
- `/tracker/company/records/add/`
- `/tracker/company/records/scan/`
- `/tracker/company/records/<pk>/`
- `/tracker/company/records/<pk>/edit/`
- `/tracker/company/records/<pk>/delete/`
- `/tracker/company/reports/expenses/`
- `/tracker/company/reports/expenses/views/<pk>/delete/`
- `/tracker/company/expense-rules/`
- `/tracker/company/expense-rules/add/`
- `/tracker/company/expense-rules/<pk>/edit/`
- `/tracker/company/expense-rules/<pk>/delete/`
- `/tracker/company/bank-reconciliation/`
- `/tracker/company/obligations/add/`
- `/tracker/company/obligations/<pk>/edit/`
- `/tracker/company/obligations/<pk>/delete/`
- `/tracker/company/obligations/seed/`
- `/tracker/company/calculators/mileage/`
- `/tracker/company/calculators/payroll/`

## Static, Media, Admin, And API

- `/api/v1/<path>` - Django DRF API
- `/admin/<path>` - Django admin
- `/static/<path>` - Django static assets
- `/media/<path>` - Django media/download assets
