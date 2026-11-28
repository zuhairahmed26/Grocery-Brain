# GroceryBrain Backend

FastAPI foundation and Phase 3 core services for the single GroceryBrain business.

## Local setup

CrewAI requires Python 3.10–3.13. The original Phase 3 environment may use an older Python version, so create a separate environment when needed (do not install globally):

```powershell
py -3.12 -m venv .venv-crewai
.\.venv-crewai\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Run from `Backend/` using a compatible virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and configure the Supabase project URL, server-only secret key, publishable key, and Cohere key/model. Never expose `SUPABASE_KEY`, `SUPABASE_PUBLISHABLE_KEY`, or `COHERE_API_KEY` in the React application. `SUPABASE_KEY` initializes a backend-only privileged client. For each authenticated request, Supabase Auth validates the user's access token and the backend creates a request-scoped client using `SUPABASE_PUBLISHABLE_KEY`, forwarding that JWT to PostgREST for RLS evaluation and profile-role lookup.

The CrewAI adapter reuses `COHERE_API_KEY` and `COHERE_MODEL` through LiteLLM's Cohere Chat provider. Initialization does not call Cohere. Stage 2 registers six typed tasks in inventory, sales, forecasting, decision, validation, and procurement-preparation order, with each task receiving only its declared upstream task outputs. The task definitions are available for construction and validation, but the orchestration service explicitly blocks all LLM-driven execution until a later stage. Existing Phase 3 business functions are exposed through per-user CrewAI tool wrappers; the authenticated request user and database client are bound outside the LLM-visible argument schema, role allowlists are enforced at binding and invocation, and tool errors are sanitized. Procurement currently receives no tools, so agents cannot create, approve, or execute purchase orders. Authorized human approval and execution remain in protected Phase 3 API workflows.

User signup/sign-in is provided by Supabase Auth. An Auth user trigger creates a `staff` profile by default. After the first user signs up, promote the initial administrator once in Supabase SQL Editor:

```sql
update public.profiles set role = 'admin' where email = 'your-admin-email';
```

Admin users can then manage profile roles through the protected backend API. Role changes should follow the project's normal change-control process.

## Database migration

Apply `supabase/migrations/202611280001_phase3_core.sql` to the Supabase project using the SQL Editor or Supabase CLI. It creates profiles, categories, products, inventory movements, sales transactions/lines, forecasts, recommendations, purchase orders/items, approval history, indexes, RLS policies, and atomic stock/sales/order RPCs. Applying the migration is a separate operator action; the application does not run DDL at startup.

RLS permits authenticated reads and limits profile data to self/admin. User-scoped reads use the request's JWT. Business writes and security-definer operations use the trusted backend secret-key client only after FastAPI token and role checks; those operations bypass RLS by design. Keep both configured keys on the backend; the React application accesses data through FastAPI only.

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

Demand forecast endpoints evaluate a simple training-mean baseline with a chronological holdout only when dated sales transactions exist. The supplied inventory CSV is not a time series and cannot train/evaluate a valid forecast. The endpoint reports feasibility and refuses to fabricate performance metrics when history is insufficient. No Cohere request is needed for these deterministic operations.

## Tests

Run the test suite without network calls or database mutations:

```powershell
python -m unittest discover -s tests -v
```

The current tests cover service calculations, temporal split behavior, API smoke responses through in-process ASGI transport, unauthenticated access rejection, CrewAI task ordering/contracts, tool authorization and binding, and disabled orchestration behavior. Ordinary tests make no Cohere requests and create no database records. Live Supabase connectivity, RLS behavior, and database RPC transitions require the migration and project credentials; verify those in a configured Supabase environment before deployment.

The read-only live RLS test in `tests/test_supabase_security.py` can be enabled by setting `SUPABASE_RLS_TEST_USER_JWT`, `SUPABASE_RLS_TEST_USER_ID`, and `SUPABASE_RLS_TEST_OTHER_PROFILE_ID` in the test process. Use a non-admin account and an existing different profile; the test performs only profile `SELECT` requests and verifies the second profile is hidden by RLS. Keep the test JWT out of source control and logs.
