# GroceryBrain Phase 5 Stage 2 — Implementation Report

**Date:** 2026-11-28
**Scope:** Frontend API/auth foundation, backend integration endpoints, persistent workflow tracking, forecast HTTP semantics, automated verification. No frontend screen, component hierarchy, stylesheet, or visual design was changed.

## Audit and existing foundation

The Stage 1 report is present in the repository as [`GroceryBrain_Frontend_Integration_Audit.md`](GroceryBrain_Frontend_Integration_Audit.md); the requested filename `PHASE_5_STAGE_1_INTEGRATION_AUDIT.md` was not present. I read the available report before implementation. It identified a frontend with no API/auth layer and prototype-local data, a backend with authenticated Phase 3 services and Phase 4 six-task CrewAI execution, a process-local workflow store, and a forecast `GET` that wrote a row.

The backend keeps FastAPI, Supabase Auth/Postgres, the separate service and user-scoped Supabase clients, deterministic Phase 3 calculations, and the six sequential Cohere/CrewAI agents. The React source components and CSS remain untouched. The frontend now has a data/service foundation, but screen mock data is intentionally still present for Stage 3 integration.

## Frontend API and authentication foundation

- Added the official `@supabase/supabase-js` SDK and `vitest` development dependency; updated `frontend/package.json` and `frontend/pnpm-lock.yaml`.
- Added `frontend/.env.example` with `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_PUBLISHABLE_KEY`. The frontend `.gitignore` now allows this example template while continuing to ignore actual `.env*` files.
- Added a singleton browser Supabase client that rejects secret/service-role key formats and enables session persistence, refresh, and callback URL session detection.
- Added Supabase auth methods for login, registration, logout, session restore, access-token retrieval, profile/role lookup through `/auth/me`, and auth-state subscriptions.
- Added a central HTTP client with configurable base URL, 15-second timeout, abort handling, bearer token injection, a single refresh-and-retry after a 401, and normalized API/network/timeout errors.
- Added typed domain service modules for authentication, products, inventory, sales, forecasting, replenishment, agent workflows, dashboard, audit, notifications, settings, and assistant availability.
- `assistantService` explicitly reports unavailable and does not send natural-language prompts to the product-ID workflow endpoint.

No service-role key, Cohere key, or server-only credential is included in frontend source. The user’s Supabase publishable key is the only Supabase credential intended for browser configuration.

## Backend endpoints and contracts

New authenticated endpoints (all under `/api/v1`):

| Method / path | Purpose and access |
|---|---|
| `GET /dashboard/metrics` | Live product/inventory counts and value, low/out-of-stock, stock availability, configured critical/expiry thresholds, purchase-order counts, selected-period sales, and prior-period metrics when both periods contain data. Admin/Manager/Staff. |
| `GET /sales/transactions` | Read-only transaction listing with dates, product/category filters, actual line totals, pagination. Admin/Manager/Staff. |
| `GET /sales/analytics` | Read-only revenue, units, transactions, daily series, product summaries, category summaries. Admin/Manager/Staff. |
| `GET /audit-events` | Filtered audit history. Admin/Manager. |
| `GET /notifications` | Current user’s notification list, with unread filter. Any authenticated role. |
| `PATCH /notifications/{notification_id}/read` | Marks only the current user’s notification read. Any authenticated role. |
| `GET /settings` | Reads the single-store settings row or returns `null` when not configured. Any authenticated role. |
| `PATCH /settings` | Updates store thresholds and configuration. Manager/Admin. |
| `POST /agents/replenishment-workflows` | Starts a bounded six-agent run after authenticating the initiating user; returns a queued run ID. Admin/Manager/Staff. |
| `GET /agents/replenishment-workflows/{workflow_id}` | Retrieves durable status and last structured results; owner, with explicit Admin cross-owner access. |
| `GET /agents/replenishment-workflows` | Owner-scoped workflow history. |
| `GET /agents/replenishment-workflows/{workflow_id}/tasks` | Ordered durable task statuses, results, and sanitized failures for the initiating user. |

Modified forecast contract:

- `GET /forecasts/{product_id}` now calculates an ephemeral response and does not insert records.
- `POST /forecasts/{product_id}` explicitly calculates and persists a forecast.
- Both return the baseline evaluation and an explicit `persisted` flag. Existing baseline logic and limits remain in use.

The existing FastAPI response validation/OpenAPI schemas were updated for analytics, dashboard, settings, workflow status, task details, and forecast operations. Common validation/auth/database errors return structured FastAPI error responses without database or credential details.

## Migration, database access, and RLS

Added [`Backend/supabase/migrations/202611280002_phase5_stage2_platform.sql`](Backend/supabase/migrations/202611280002_phase5_stage2_platform.sql), to apply **after** the existing Phase 3 migration. It creates:

- `agent_workflows` and `agent_workflow_tasks`, including owner, workflow type, lifecycle timestamps/status, request, per-task status/output/failure, last successful task, and structured partial/final result.
- `audit_events`, `notifications`, and the singleton `store_settings` table, with relevant indexes and data constraints.
- Owner/role-scoped RLS. Workflow/task records are readable under owner/admin policies; workflow writes and atomic checkpointing are service-role-only. Notification reads and `read_at` updates are owner-scoped. Settings reads are authenticated; writes require Manager/Admin. Audit reads are Manager/Admin (or the actor’s own record), with trigger/service-role inserts.
- `SECURITY INVOKER` dashboard and sales aggregate RPCs, so reads continue under the requesting user’s RLS visibility.
- Business mutation audit triggers that store action names and changed field names, not raw row values. Actor attribution is taken from the affected records or the authenticated backend’s explicit audit event.
- Actual-event notification triggers for low stock, new recommendations, pending/status-changed purchase orders, and terminal workflow results.
- A service-role-only `checkpoint_agent_workflow_task` RPC. It validates sequential task state transitions and atomically persists a successful task’s output together with the parent workflow’s partial result.

The existing Phase 3 purchase-order decision RPC is replaced compatibly to retain the same approval/rejection/execution transitions while attributing audit events to the authorized actor. It still does not contact a supplier, and no agent can approve or execute an order.

Database analytics reads use the JWT-scoped client. Elevated service access is limited to already-authorized business writes, workflow-state persistence/recovery, and internal event-trigger work. The authenticated user’s JWT and either Supabase key are not sent to Cohere. No RLS policy was weakened.

**The migration has not been applied to Supabase and no live database test was performed.** The migration has only been reviewed by source inspection and text-based policy/contract tests. It must be applied and verified in the intended Supabase project before using the new database-backed endpoints. No production records were created or changed during implementation.

## Persistent workflow behavior and recovery

Starting a workflow writes one owner-associated run and six queued task records before scheduling the existing bounded sequential CrewAI execution. Actual CrewAI lifecycle events record task start/failure timestamps; successful Pydantic-validated outputs are stored through the atomic checkpoint RPC. Status/history/task reads use the authenticated user's RLS-scoped client, and cross-user access returns not found. Admin access to another user's overall workflow is supported by the existing admin RLS rule; task detail remains owner-only.

Workflow records and completed task results survive process restarts. On application startup, queued/running rows are marked `interrupted`; active task rows are marked interrupted, remaining queued rows skipped, and no task is retried. This is intentionally non-resumable to avoid replaying future non-idempotent operations. Use one backend process: startup recovery treats all unfinished rows as interrupted, so a multi-worker deployment would need a worker lease/ownership design first. If the new migration is absent, recovery logs a sanitized error and the API still starts; the new database endpoints will fail until the migration is installed.

## Audit, notifications, and settings

- Product create/update, stock movements, sales, persisted forecasts, replenishment recommendations, purchase-order transitions/history, and workflow/task transitions are represented by database audit triggers. Profile role changes and failed internal execution attempts receive explicit actor-attributed events from backend code. Sensitive values are excluded from trigger metadata.
- Notifications are generated only from actual database events. Reads and read-state updates are user-isolated. A low-stock alert is emitted on a transition to the configured product reorder boundary (or zero stock).
- Settings cover store identity/currency/timezone, critical-stock and expiry thresholds, safety stock, minimum order quantity, and approval-cost threshold. Thresholds remain `null` until configured, rather than inventing values. Stored safety stock, minimum quantity, and cost threshold are consumed by deterministic recommendation/reorder calculations; environment defaults remain in effect for unset values.

## Assistant status

No assistant API was added. The existing six-agent flow is a product-ID-based structured workflow and does not provide safe general natural-language intent resolution or grounded conversational retrieval. Returning a canned response or relabeling a replenishment workflow as chat would be misleading. The frontend service therefore exposes assistant unavailability without producing mock answers. A separate grounded, role-aware assistant design is required before a chat endpoint can be implemented.

## Automated verification

- Backend: complete suite **69 passed, 1 skipped** using `Backend/.venv-crewai` (Python 3.12). The skipped test is the existing live Supabase RLS test because its dedicated test-account variables are not configured. Tests use mocked DB/LLM interactions; this does not verify a deployed migration, live RLS, triggers/RPCs, or live Cohere connectivity.
- Frontend: **10 tests passed** for user token attachment, absent sessions, single refresh retry, API/network error handling, timeout, public requests, and Supabase auth operations.
- Frontend: `pnpm exec tsc --noEmit` passed.
- Frontend: `pnpm build` passed with Vite 8.1.7.
- Backend: `python -m compileall -q app tests` passed.
- No live Cohere request, production database write, purchase-order operation, or frontend screen integration was performed.
- The checked source diff does not modify frontend `src/App.tsx`, `src/AgentCommandCenter.tsx`, CSS, or other screen components. Only frontend integration support, dependency/configuration, and tests were added.

## Remaining limitations and manual setup

1. Apply `Backend/supabase/migrations/202611280002_phase5_stage2_platform.sql` after the Phase 3 migration in the intended project. Do not rerun the Phase 3 migration.
2. Configure frontend variables in `frontend/.env.local` (copy from `.env.example`) with the backend URL, Supabase URL, and **publishable** key. Never put a secret/service-role key in Vite variables.
3. The user must sign in/register via the supplied auth service before protected API requests can work. Existing screens are not wired to these services until Stage 3.
4. Set `critical_stock_threshold` and/or `expiry_warning_days` in settings to enable those dashboard metrics. Until supplied, the API returns `null` for the corresponding threshold-dependent metric.
5. Historical comparisons are returned only when a date range is provided and actual records exist for both periods. Existing CSV snapshot columns are not treated as dated sales transactions.
6. Audit/event and workflow SQL behavior requires live project verification after migration. The migration has not been executed against PostgreSQL in this workspace.
7. General assistant/chat, historical stock movement listing, agent event streaming/cancel/resume, and full UI data replacement remain unsupported or deferred to Stage 3.

## Local run commands (Windows PowerShell)

Backend, from `Backend/`:

```powershell
.\.venv-crewai\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Frontend, from `frontend/`:

```powershell
pnpm install --frozen-lockfile
pnpm dev
```

Frontend verification:

```powershell
pnpm test
pnpm exec tsc --noEmit
pnpm build
```

Backend verification:

```powershell
python -m unittest discover -s tests -v
```

## Recommended Stage 3 sequence

1. Apply the migration in a non-production Supabase project and verify schema, function grants, RLS behavior, actor attribution, triggers, and aggregate results with actual test users/data.
2. Add or confirm auth-facing React provider/login entry points only with approval for visible changes; otherwise invoke the auth foundation from existing permitted interactions.
3. Replace screen data through the new typed service/adapters while preserving every existing component/layout/style; add explicit request loading/error behavior only using existing states or after discussion if a visible state is unavoidable.
4. Integrate dashboard/sales/product/replenishment views with actual endpoints and no silent mock fallback.
5. Connect workflow screens to durable start/history/status/task APIs; keep approval and execution in existing Manager/Admin purchase-order APIs.
6. Run live RLS tests with real Admin/Manager/Staff test accounts and validate API contracts against the deployed schema before production rollout.
