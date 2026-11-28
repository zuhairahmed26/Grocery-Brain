# GroceryBrain Backend

FastAPI foundation and Phase 3 core services for the single GroceryBrain business.

## Local setup

Use the project's single supported backend environment: Python 3.12 in `.venv-crewai`. Do not install backend packages globally. From `Backend/`, create the environment if it does not exist, activate it, and install the declared dependencies:

```powershell
py -3.12 -m venv .venv-crewai
.\.venv-crewai\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the API from `Backend/` with the active `.venv-crewai` environment:

```powershell
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and configure the Supabase project URL, server-only secret key, publishable key, and Cohere key/model. Never expose `SUPABASE_KEY`, `SUPABASE_PUBLISHABLE_KEY`, or `COHERE_API_KEY` in the React application. `SUPABASE_KEY` initializes a backend-only privileged client. For each authenticated request, Supabase Auth validates the user's access token and the backend creates a request-scoped client using `SUPABASE_PUBLISHABLE_KEY`, forwarding that JWT to PostgREST for RLS evaluation and profile-role lookup.

The CrewAI adapter reuses `COHERE_API_KEY` and `COHERE_MODEL` through LiteLLM's Cohere Chat provider. It uses a 25-second provider timeout, bounded output tokens, no provider retries, and agents have bounded iterations/execution time. The six tasks run sequentially in inventory, sales, forecasting, decision, validation, and procurement-preparation order; task outputs are Pydantic validated before downstream execution. Recommendation validation is independently checked through the existing deterministic Phase 3 service before procurement preparation. Procurement has no tools and cannot create, approve, or execute purchase orders. Human approval and execution remain in protected Phase 3 API workflows.

Authenticated users can submit `POST /api/v1/agents/replenishment-workflows` and poll `GET /api/v1/agents/replenishment-workflows/{workflow_id}` for progress and results. Runs execute in a bounded in-process background worker. Grocery data tools use a fresh publishable-key Supabase client with the verified user's JWT; the JWT and database client are not sent to Cohere. Workflow state writes use a narrow server-only store operation after the route authenticates the initiating user, while reads use the user's JWT and RLS. Six task checkpoints and structured outputs are durable. A process restart marks queued/running workflows interrupted and does not retry them; safe resume is not implemented. Use one backend process because startup recovery treats all unfinished records as interrupted.

User signup/sign-in is provided by Supabase Auth. An Auth user trigger creates a `staff` profile by default. After the first user signs up, promote the initial administrator once in Supabase SQL Editor:

```sql
update public.profiles set role = 'admin' where email = 'your-admin-email';
```

Admin users can then manage profile roles through the protected backend API. Role changes should follow the project's normal change-control process.

## Database migration

Apply `supabase/migrations/202611280001_phase3_core.sql` to the Supabase project using the SQL Editor or Supabase CLI. It creates profiles, categories, products, inventory movements, sales transactions/lines, forecasts, recommendations, purchase orders/items, approval history, indexes, RLS policies, and atomic stock/sales/order RPCs. Applying the migration is a separate operator action; the application does not run DDL at startup.

RLS permits authenticated reads and limits profile data to self/admin. User-scoped reads use the request's JWT. Business writes and security-definer operations use the trusted backend secret-key client only after FastAPI token and role checks; those operations bypass RLS by design. Keep both configured keys on the backend; the React application accesses data through FastAPI only.

Apply `supabase/migrations/202611280002_phase5_stage2_platform.sql` after the Phase 3 migration. It adds durable agent workflow/task records, audit events, notifications, single-store settings, read-only dashboard/sales analytics RPCs, audit/notification triggers, RLS policies, and a service-role-only atomic task checkpoint RPC. It does not create business records or backfill synthetic events. Apply it using the Supabase SQL Editor (or the already-linked Supabase CLI); do not rerun the Phase 3 migration. App startup does not run DDL. Without this migration, these new endpoints cannot read/write their backing tables.

Workflow owners and admins can read workflow records according to RLS; task and workflow writes are restricted to the backend service role and the API accepts no caller-supplied owner ID. The backend only uses that elevated path for workflow tracking after Supabase Auth verifies the request and the user's role. CrewAI business tools remain bound to the user's publishable-key/JWT client. Audit records are written transactionally by database triggers for business mutations; metadata stores operation/changed field names, not row values. Profile role changes and failed execution attempts are explicitly actor-attributed by backend code. Notifications are created only by actual low-stock, recommendation, purchase-order, or workflow events. Users can read only their own notifications and update only `read_at`.

## Dataset import

The root CSV is available at `../Grocery_Inventory_and_Sales_Dataset.csv`. First run a read-only validation:

```powershell
python -m scripts.import_dataset
```

Only pass `--apply` after reviewing the quality summary and confirming the mapping:

```powershell
python -m scripts.import_dataset --apply
```

The importer upserts products/categories and reports date-order anomalies and missing categories. It intentionally does **not** convert the undated `sales_volume` snapshot into fake sales transactions. Product/ supplier IDs, date semantics, units, price meaning, and currency should be confirmed before operational use.

## API and business rules

The foundation endpoints remain `/` and `/health`. Authenticated Phase 3 endpoints are versioned under `/api/v1`; send `Authorization: Bearer <Supabase access token>`. `/api/v1/auth/me` returns the verified profile. Roles are `admin`, `manager`, and `staff`; staff can read products, record inventory/sales activity, inspect analysis, and create proposals. Manager/admin can manage product records, generate purchase-order drafts, approve/reject orders, and record execution. Admin can manage profiles/roles.

Purchase recommendations and purchase orders are distinct. Recommendations are validated and saved as `pending_approval`; creating a purchase order from one creates a draft order in `pending_approval`. Manager/admin approval is required before the order may transition to `executed`. Execution records an internal status only; supplier transmission is not implemented because no supplier integration is configured.

`GET /api/v1/forecasts/{product_id}` computes an ephemeral result and never writes. `POST /api/v1/forecasts/{product_id}` explicitly persists a forecast. Both use the existing naive baseline and dated sales data; the supplied inventory CSV is not a time series and cannot train/evaluate a valid forecast. The endpoint reports limitations and does not fabricate performance metrics when history is insufficient. No Cohere request is needed for this deterministic operation.

## Phase 5 Stage 2 endpoint contracts

Every API route below is under `/api/v1`, uses `Authorization: Bearer <Supabase access token>`, and validates that token through Supabase Auth. Errors use FastAPI JSON `detail`; common responses are `401` invalid/missing session, `403` role denied, `422` invalid input, and `502` database failure. GET endpoints are read-only.

| Method / path | Access | Request and response | Side effects / service |
|---|---|---|---|
| `GET /dashboard/metrics` | Admin, Manager, Staff | Optional `start`, `end`, `expiry_days`; response includes product/inventory totals, configured critical/expiry thresholds, PO status counts, sales aggregates, and prior-period data only when both periods have records. | Read-only invoker RPC under caller RLS; `GroceryRepository.dashboard_metrics`. `critical_stock_products` is null until configured; expiry risk is null until a warning period is configured or provided. |
| `GET /sales/transactions` | Admin, Manager, Staff | Optional `start`, `end`, external `product_id`, `category_id`, `limit`, `offset`; returns transaction rows with actual line, unit, revenue, and product/category data. | Read-only RLS invoker RPC; `GroceryRepository.sales_transactions`. |
| `GET /sales/analytics` | Admin, Manager, Staff | Optional `start`, `end`; returns units, revenue, transaction count, daily series, product and category summaries. | Read-only RLS invoker RPC; `GroceryRepository.sales_analytics`. |
| `GET /audit-events` | Admin, Manager | Optional `limit`, `offset`, `event_type`, `start`, `end`; returns actor-attributed events and non-sensitive metadata. | Read-only; audit RLS plus manager/admin endpoint gate. |
| `GET /notifications` | Any authenticated role | Optional `limit`, `offset`, `unread_only`; returns caller's notifications. | Read-only and owner-isolated by RLS. |
| `PATCH /notifications/{notification_id}/read` | Any authenticated role | Empty body; returns updated notification or `404`. | Updates only `read_at`, scoped to owner by RLS. |
| `GET /settings` | Any authenticated role | No body; returns the singleton settings row or `null` when not configured. | Read-only; does not expose server secrets. |
| `PATCH /settings` | Admin, Manager | Partial `StoreSettings` JSON (store name, currency/timezone, thresholds, safety stock, minimum order quantity, approval cost threshold); returns persisted row. | RLS checked settings upsert/update; changes affect later deterministic reorder calculations. Empty body is `422`. |
| `POST /agents/replenishment-workflows` | Admin, Manager, Staff | `{ "product_ids": ["..."] }`; returns queued `WorkflowRunView` with workflow ID/status/timestamps. `503` when bounded capacity is full. | Persists the run and six queued task rows, then schedules bounded sequential execution. Never approves or executes an order. |
| `GET /agents/replenishment-workflows` | Any authenticated role | `limit`, `offset`; returns the caller's workflow history page. | Owner-scoped RLS read. |
| `GET /agents/replenishment-workflows/{workflow_id}` | Owner; Admin may retrieve another user's run | No body; returns durable state and last successful structured result, or `404`. | Owner-scoped RLS read; Admin access is explicit. |
| `GET /agents/replenishment-workflows/{workflow_id}/tasks` | Initiating owner | No body; returns ordered task states, outputs and sanitized failures, or `404`. | Owner-scoped RLS read. |
| `GET /forecasts/{product_id}` | Admin, Manager, Staff | No body; returns calculated forecast/evaluation and `persisted: false`. | Read-only historical sales query and in-memory calculation. |
| `POST /forecasts/{product_id}` | Admin, Manager, Staff | No body; returns forecast/evaluation and `persisted: true`. | Explicitly inserts one forecast record through authorized backend service. Repeated writes are explicit caller actions, not browser refresh side effects. |

The existing six-agent workflow is not a free-form assistant API. There is intentionally no `/assistant` endpoint or fake chat response in this stage. A grounded assistant requires a separate intent/tool design with role-filtered data retrieval and response provenance before it can be safely exposed.

## Tests

Run the test suite without network calls or database mutations:

```powershell
python -m unittest discover -s tests -v
```

The current tests cover service calculations, temporal split behavior, authenticated endpoint contracts, forecast read/write semantics, CrewAI task ordering/contracts, tool authorization and binding, durable workflow persistence/recovery using mocks, and frontend API/auth handling. Ordinary tests make no Cohere requests and create no live database records. Live Supabase connectivity, deployed migration/RLS behavior, SQL trigger/RPC execution, and end-to-end multi-agent results are not covered by those mocks and require a configured Supabase environment before deployment.

The read-only live RLS test in `tests/test_supabase_security.py` can be enabled by setting `SUPABASE_RLS_TEST_USER_JWT`, `SUPABASE_RLS_TEST_USER_ID`, and `SUPABASE_RLS_TEST_OTHER_PROFILE_ID` in the test process. Use a non-admin account and an existing different profile; the test performs only profile `SELECT` requests and verifies the second profile is hidden by RLS. Keep the test JWT out of source control and logs.
