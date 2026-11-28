# GroceryBrain

GroceryBrain is a single-store grocery inventory and sales management application. It combines a React frontend with a FastAPI backend, Supabase Auth/PostgreSQL, and a bounded six-agent CrewAI workflow using Cohere. Purchase recommendations remain subject to human approval.

## Repository layout

```text
Frontend/                         React, TypeScript, Vite application
Backend/                          FastAPI application and Python services
Backend/app/api/                  Authenticated API routes
Backend/app/services/             Supabase, forecasting, replenishment, and workflow services
Backend/supabase/migrations/      Database migrations
Backend/scripts/                  Dataset and legacy inventory migration utilities
Grocery_Inventory_and_Sales_Dataset.csv
GroceryBrain_Project_Proposal.pdf
```

The database catalog is populated from the existing `grocery_inventory` table into the application `products` and `categories` tables. The CSV is a local project artifact and is not loaded automatically. The inventory data's `sales_volume` is a snapshot; it is not dated sales history. Sales analytics and dated forecasting require actual rows in `sales_transactions` and `sales_lines`.

## Requirements

- Windows PowerShell
- Python 3.12
- Node.js and pnpm
- A configured Supabase project and Cohere API key

Use `Backend/.venv-crewai` as the supported backend environment. Do not install backend packages globally.

## Backend setup and run

From the repository root:

```powershell
cd Backend
py -3.12 -m venv .venv-crewai  # only if the environment does not exist
.\.venv-crewai\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `Backend/.env` from `Backend/.env.example` and fill in the values locally. Keep that file private and never put the Supabase secret key or Cohere API key in frontend variables.

```powershell
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`; interactive API documentation is at `http://127.0.0.1:8000/docs`. Health check: `http://127.0.0.1:8000/health`.

## Frontend setup and run

Open a second PowerShell window at the repository root:

```powershell
cd Frontend
pnpm install
```

Configure `Frontend/.env.local` with the backend URL and Supabase URL plus **publishable** key. Never use a Supabase secret/service-role key in a `VITE_` variable.

```dotenv
VITE_API_BASE_URL=http://localhost:8000/api/v1
VITE_SUPABASE_URL=https://<your-project>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<your-publishable-key>
```

Start the development server:

```powershell
pnpm dev
```

Vite prints the local URL, commonly `http://localhost:5173`.

## Authentication and data access

Sign in through Supabase Auth. The backend validates the bearer token and resolves the user's profile and role (`admin`, `manager`, or `staff`). Frontend API calls attach the active Supabase access token. Backend database reads use a request-scoped client forwarding the user's JWT so Supabase RLS applies; the backend-only secret client is reserved for authorized trusted operations.

The main API is under `/api/v1`. Useful read endpoints include:

- `GET /auth/me`
- `GET /products`
- `GET /dashboard/metrics`
- `GET /sales/transactions` and `GET /sales/analytics`
- `GET /replenishment/recommendations` and `GET /replenishment/purchase-orders`
- `GET /agents/replenishment-workflows`
- `GET /notifications` and `GET /settings`

See [Backend/README.md](Backend/README.md) for endpoint contracts, roles, database setup, and operational details.

## Database and safety

The schema migrations are in `Backend/supabase/migrations/`. They are applied separately by an operator; application startup does not run migrations. Do not rerun migrations against an existing database without reviewing their contents and state.

The legacy inventory migration utility is `Backend/scripts/migrate_grocery_inventory.py`. Its default mode is read-only validation; `--apply` explicitly enables category/product upserts. It does not write sales transactions. Review the script report and confirm the target project before applying it.

Agent workflows prepare replenishment information only. Purchase orders require authorized human approval, and execution is a separate protected backend operation. There is no supplier integration.

## Tests and build

Backend (from `Backend/` with `.venv-crewai` active):

```powershell
python -m unittest discover -s tests -v
```

Frontend (from `Frontend/`):

```powershell
pnpm test
pnpm exec tsc --noEmit
pnpm build
```

Automated tests use isolated fixtures/mocks where appropriate; they do not by themselves verify live Supabase RLS or Cohere execution.

## Project documentation

- [Backend setup, migrations, and API details](Backend/README.md)
- [Architecture analysis](GroceryBrain_Architecture_Report.md)
- [Frontend/backend integration audit](GroceryBrain_Frontend_Integration_Audit.md)
- [Phase 5 Stage 2 implementation report](PHASE_5_STAGE_2_IMPLEMENTATION_REPORT.md)
- [Phase 5 Stage 3 implementation report](PHASE_5_STAGE_3_IMPLEMENTATION_REPORT.md)
- [Phase 5 Stage 4 verification report](PHASE_5_STAGE_4_IMPLEMENTATION_REPORT.md)
