# GroceryBrain Architecture and Implementation Plan

**Phase 2 deliverable — read-only analysis**  
**Analysis date:** 2026-11-28  
**Scope:** proposal, supplied CSV, current React source, and committed FastAPI foundation. No application code, frontend source, database, or dependency list was changed for this analysis.

## 1. Executive summary

The proposal describes a six-agent grocery replenishment decision system. Its center is a supervised workflow, not an LLM making stock decisions: data and a demand estimate feed deterministic quantity and business-rule checks; a supervisor coordinates parallel work and replans rejected proposals; a human approves selected high-risk actions. The proposed loop is **Analyze → Predict → Decide → Validate → Act → Observe → Replan**.

The supplied inventory CSV has 990 product-level rows and fields for current stock, reorder thresholds, one sales-volume value, unit price, turnover, status, three dates, supplier labels, and warehouse location. It does not contain transaction-level sales, dated demand history, costs, receipts, lead times, or explicit order history. Its date columns are inconsistent (nearly half of received dates occur after last-order dates and nearly half of last-order dates occur after expiration dates). It is not sufficient to substantiate time-series forecasting, revenue-by-day charts, or the model accuracy currently displayed in the UI. The first backend phase should therefore focus on data validation, inventory read APIs, deterministic analytics, and safe replenishment proposals; predictive ML should wait for a valid target and trustworthy history.

The existing frontend is a highly developed demo prototype. `Frontend/src/App.tsx` contains the screens, sample product rows, metrics, chart coordinates, interaction state, approval queue, audit records, and export logic. `Frontend/src/AgentCommandCenter.tsx` scripts a full six-agent workflow simulation. The app explicitly states that there is no backend or live external action. Preserve its visual design and interaction flow during later integration, while replacing demo values and simulated actions with typed API responses.

**Recommendation:** use FastAPI with versioned REST endpoints; Pydantic request/response schemas; service modules for data, analytics, inventory, replenishment, ML, and Cohere; Supabase/Postgres as persistence; deterministic Python orchestration for the seven-stage control loop; and an LLM only for natural-language intent parsing and explanation. Keep all order execution behind explicit policies and, initially, human approval. The current stack is sufficient. The proposal's CrewAI preference is explicit, but CrewAI should be evaluated against a lightweight orchestrator and adopted only if its value in workflow state, retries, and observability justifies an extra runtime dependency.

## 2. Evidence labels

- **Proposal requirement** means explicitly stated in the complete two-page project proposal.
- **Frontend-derived requirement** means an existing screen or interaction implies the need.
- **Technical recommendation** means a proposed implementation choice, not a commitment already made in source documents.
- **Unresolved decision** means product or operational policy needs owner input before implementation.

## 3. Proposal analysis

### 3.1 Objectives, users, and requirements

**Proposal requirement:** GroceryBrain is an autonomous grocery-operations system for routine restocking decisions. It analyzes inventory and sales data, estimates product demand, proposes replenishment, validates its decisions, acts when allowed, and involves a human when risk is high. The proposal identifies store operators as requesters/approvers and names two project members responsible for data/ML/analysis-agent work and orchestration/validation/testing work. It does not describe a multi-tenant customer model or user roles beyond human oversight.

| Type | Requirements stated in proposal |
|---|---|
| Functional | Monitor stock, reorder levels, product status, and expiry risk; analyze sales volume, product/category performance, and inventory turnover; estimate product-level demand; calculate replenishment decisions; validate discontinued products, unnecessary/excessive orders, and conflicts; replan after rejection or an implausible outcome; request human approval for selected high-risk actions; log actions and workflow history; demonstrate the full cycle on realistic inventory scenarios. |
| ML | Clean and encode data; engineer features; split train/validation/test data; compare Linear Regression, Random Forest, and Gradient Boosting; report MAE, RMSE, and R² for regression; send product-level estimate or demand category to Reorder. |
| Non-functional / quality | Correct decisions, accurate reorders, prevention of inappropriate actions, task completion, successful replanning, reliable tool execution, traceable actions, and a live full-cycle demo. Evaluation scenarios are listed in §3.4. |
| User-facing deliverable | A working prototype with a simple interface for requesting inventory/replenishment operations, analysis tools, automated decisions with risk checks, selected human approvals, action logs, workflow history, and live demo. |

The proposal does **not** specify authentication, authorization roles, store tenancy, notification channels, supplier integrations, operating hours, service-level targets, backup/retention, or deployment environment.

### 3.2 Required agent specification

All six named agents are included below. The proposal gives responsibilities and a high-level flow but not detailed JSON contracts or tools; those contracts are recommendations derived from the described behavior.

| Agent | Responsibility | Input | Output | Tools/Dependencies |
|---|---|---|---|---|
| Manager / Supervisor | Accept user request, coordinate agents/workflow, merge results, trigger replanning when a proposal is rejected or outcome looks wrong, explain result. | User intent, store context, structured outputs/errors from Inventory, Sales Analysis, Demand Prediction, Reorder, Validator, policy limits. | Workflow state, delegated task plan, consolidated result, replan feedback/constraints, user-facing explanation. | Proposal names coordination and conditional flows (CrewAI); recommended tools: request parser, task dispatcher, workflow-state store, retry/replan controller. Optional Cohere call for intent parsing/explanation only. |
| Inventory | Watch stock, reorder level, product status, expiry dates; flag inventory risk. | Product/store filters, inventory records, as-of time, thresholds. | Product-level stock status and risk flags, records below thresholds, expiry candidates, structured data-quality warnings. | Dataset/database read, deterministic stock/expiry rules; no LLM required. |
| Sales Analysis | Analyze sales volume, product/category performance, inventory turnover. | Product/category filters, historical sales records or CSV snapshot, time window (if valid). | Aggregates, rankings, trends only when time-grained facts exist, feature set for demand estimation. | Dataset/database read and Pandas/SQL aggregation; no LLM required. |
| Demand Prediction | Estimate how much of each product will be needed, using a trained ML model; proposal also permits a demand category. | Product ID and cleaned features such as sales, stock, reorder level, unit price, category, status, and defensible date features. | Versioned product-level numeric estimate or demand category, model/version, confidence/limitations. | Scikit-learn pipeline/model registry and feature pipeline. No LLM required. Current CSV does not support valid supervised time-series labels. |
| Reorder | Combine stock, sales analysis, demand estimate to decide whether and how much to reorder. | Current stock, reorder level, forecast/estimate, policy buffer, product status, supplier/order constraints. | Explainable replenishment proposal with quantity, cost if cost data exists, reason, assumptions, and required approval level. | Deterministic quantity calculator, product/supplier reads; no LLM required. |
| Risk / Validator | Check every proposed action for discontinued items, unnecessary/excessive orders, and conflicting information. | Proposal, current product state, policy, data freshness, supplier availability and budget inputs. | Pass/reject/needs-human-review result, rule IDs, reason codes, replan instructions. | Deterministic business rules and state re-read; human approval workflow. No LLM required. |

### 3.3 Inter-agent flow and dependencies

Inventory and Sales Analysis run in parallel. Their outputs feed Demand Prediction; its estimate, together with stock and policy constraints, feeds Reorder. Risk / Validator may reject, accept, or require human approval. On rejection, feedback goes to Manager / Supervisor, which sends revised constraints to Reorder and repeats validation. Only accepted and authorized actions proceed to Act; the system then observes the outcome and can replan again.

```mermaid
flowchart LR
  U[Operator request] --> M[Manager / Supervisor]
  M --> I[Inventory Agent]
  M --> S[Sales Analysis Agent]
  I --> D[Demand Prediction Agent]
  S --> D
  I --> R[Reorder Agent]
  D --> R
  R --> V[Risk / Validator Agent]
  V -->|reject / constraints| M
  M -->|revise| R
  V -->|approval required| H[Human approval]
  H -->|approve| X[Controlled action]
  V -->|pass under policy| X
  X --> O[Observe and audit]
  O -->|outcome issue| M
  M --> Z[Result and explanation]
  V --> Z
```

**Proposal requirement:** CrewAI is named for specialized agents, structured workflows, state management, and conditional flows. **Technical recommendation:** start with explicit typed Python service calls under a central workflow state machine; do not allow autonomous agents to call each other through unconstrained LLM text. This makes validation, replay, and audit deterministic. A CrewAI Flow adapter can be evaluated in a separate spike if a required feature is missing. Do not add a second orchestration framework alongside CrewAI without a concrete gap.

### 3.4 Evaluation cases and success criteria

The proposal explicitly calls for: below-threshold stock and sufficient-stock controls; discontinued and backordered products; high demand with insufficient stock; excessive order quantity; conflicting inventory conditions; a valid executable order; and an invalid decision that triggers replanning. Evaluate decision correctness, reorder accuracy, blocked inappropriate actions, completion, successful replanning, tool reliability, and traceability. ML evaluation is MAE, RMSE, and R² on the same held-out evaluation data for each candidate model.

## 4. Dataset analysis

### 4.1 Shape, schema, and sample

The supplied CSV was read with the installed Pandas package; no import or data write occurred. It contains **990 rows × 16 columns**, zero fully duplicated rows, and one missing value. `product_id` is unique for every row; despite the column name, `supplier_id` is also unique in every row. `warehouse_location` is unique in every row.

| Column | Parsed type | Non-null unique values | Missing | Observed values / range |
|---|---:|---:|---:|---|
| `product_id` | string | 990 | 0 | All unique identifiers. |
| `product_name` | string | 121 | 0 | 121 labels reused among 990 rows. |
| `category` | string | 8 incl. null | 1 | Fruits & Vegetables 331; Dairy 180; Grains & Pulses 162; Seafood 90; Oils & Fats 77; Beverages 75; Bakery 74; one missing. |
| `supplier_id` | string | 990 | 0 | Every row has a distinct supplier identifier; not a reusable supplier dimension. |
| `supplier_name` | string | 350 | 0 | Labels repeat, but IDs do not map as a stable supplier key. |
| `stock_quantity` | int64 | 91 | 0 | 10–100; mean 55.61, median 56, SD 26.30. |
| `reorder_level` | int64 | 100 | 0 | 1–100; mean 51.22, median 53. |
| `reorder_quantity` | int64 | 100 | 0 | 1–100; mean 51.91, median 54. |
| `unit_price` | float64 | 112 | 0 | 0.20–98.43; mean 5.92, median 4.225. Cost/profit meaning and currency unspecified. |
| `date_received` | string → date | 351 | 0 | 2024-02-25 to 2025-02-24. |
| `last_order_date` | string → date | 332 | 0 | 2024-02-25 to 2025-02-24. |
| `expiration_date` | string → date | 341 | 0 | 2024-02-25 to 2025-02-24. |
| `warehouse_location` | string | 990 | 0 | Unique address-like string per row. |
| `sales_volume` | int64 | 81 | 0 | 20–100; mean 58.93, median 58, SD 23.00. Time window and unit are absent. |
| `inventory_turnover_rate` | int64 | 100 | 0 | 1–100; mean 50.15, median 50; unit/period absent. |
| `status` | string | 3 | 0 | Discontinued 333; Active 332; Backordered 325. |

Example rows (abridged): Sushi Rice (Grains & Pulses, stock 22, reorder level 72, sales volume 32, Discontinued); Arabica Coffee (stock 45, level 77, sales 85, Discontinued); Black Rice (stock 30, level 38, sales 31, Backordered). Names repeat under different product IDs and supplier labels.

### 4.2 Quality and relationships

- One category is missing; categories in the CSV also do not match the UI's set (`Produce`, `Dairy & Eggs`, `Pantry`, etc.). A governed category mapping and explicit unknown category policy are needed.
- All three date columns parse as dates, but relationships are suspect: `date_received > last_order_date` in 475 rows; `last_order_date > expiration_date` in 503 rows; `date_received > expiration_date` in 496 rows. Dates cover a one-year span but are record attributes, not multiple dated sales observations for a product.
- `product_id`, `supplier_id`, and `warehouse_location` are unique across all 990 rows, which prevents meaningful joins to repeated supplier/location entities without external reference data. `product_name` has only 121 distinct values, so name alone cannot be treated as a key.
- Status labels are balanced (~one third each) and may not reflect operational real-world prevalence. Status, stock, sales, reorder quantities, and turnover all occupy coarse, bounded ranges; investigate source generation/meaning before operational reliance.
- Pearson correlations among numeric columns are near zero; e.g. `sales_volume` vs `stock_quantity` 0.032, vs `reorder_level` 0.005, vs `unit_price` -0.009, vs `inventory_turnover_rate` 0.062. This is weak evidence of a meaningful predictive relationship. It is not proof of no relationship, but suggests the file may be synthetic or independently sampled.
- Example price is not linked to cost, currency is not declared, stock units are unspecified, and there are no transaction IDs, dates for sales, quantity received, lead times, supplier terms, waste/shrinkage, promotions, or stockout periods.
- Do not calculate time-based revenue from `sales_volume × unit_price` until the sales window, meaning of volume, and whether price is selling price are confirmed.

### 4.3 Fit for requested functionality

| Capability | Feasibility from this CSV | Reason / additional data needed |
|---|---|---|
| Current stock health and threshold alerts | **Suitable after validation** | Has stock, reorder level, product status. Confirm units and policy; missing category does not block threshold checks. |
| Replenishment proposal baseline | **Partly suitable** | Can flag active products below reorder level and propose existing `reorder_quantity` as a configured suggestion. Cannot derive optimal quantity without lead time, time-windowed demand, safety-stock policy, and pack size. Backordered/discontinued need guarded rules. |
| Expiry-risk list | **Partly suitable** | Has expiration date; data has chronology anomalies, and no as-of freshness or lot quantities. Validate dates and model stock by lot before FEFO/waste decisions. |
| Product/category ranking | **Partly suitable** | `sales_volume` and turnover allow cross-sectional ranking if definitions are confirmed. There is no time grouping for trend/growth. Category count is small and one value missing. |
| Revenue / sales analytics | **Not reliably supported** | No sales transactions, sale price definition, timestamps, discounts, or return records. Cross-sectional proxy only after semantics are established. |
| Product-level demand estimation | **Exploratory only** | `sales_volume` could be a supervised target only if its time horizon and units are known. Cross-sectional features are weakly associated, and labels are not a future demand outcome. |
| Time-series forecasting | **Not supported** | No dated per-product sales series, only one aggregate-like sales value per product. A 365-day span of inventory attribute dates does not form a time series. |
| Product categorization | **Not a useful target as provided** | `category` already exists for 989 rows; no verified training labels/product text corpus, and one category is missing. Normalize taxonomy instead. |
| Supplier analysis / delivery forecasting | **Not supported** | Unique `supplier_id`, no order/receipt transactions or lead times. Repeated names cannot safely establish identity. |

## 5. Machine-learning recommendations

### 5.1 Proposed candidate models and what is actually feasible

| Model/problem | Inputs | Target | Preprocessing | Model family | Agent consumption / feasibility |
|---|---|---|---|---|---|
| **Future demand estimate (defer until history exists)** | Product ID/category, dated lagged units sold, rolling means, calendar, price/promotions, stockout flags; later possibly supplier/lead time. | Units sold over a defined future horizon per product. | Validate transactions, aggregate to product-day/week, add zero-sales dates carefully, handle stockout-censored demand, temporal splits by date, encode category, prevent leakage, baseline comparison. | Seasonal-naive baseline first; then per-product/global pooled gradient boosting or Random Forest on lags; evaluate MAE/RMSE and scale-aware baselines, with R² as proposal metric. | Demand Prediction returns estimate plus horizon/model/version/quality. Reorder uses it with lead time and buffer. **Not trainable validly on current CSV** because there is no dated sales target. |
| **Cross-sectional sales-volume estimation (exploratory demonstration only)** | Existing product attributes, category, stock, price, turnover, status, dates only if semantics are meaningful. | Existing `sales_volume`. | Validate definitions, outliers, feature leakage/target overlap, impute one missing category, one-hot encode, use robust validation; compare simple mean/category baseline. | Linear Regression, Random Forest Regressor, Gradient Boosting Regressor as named in proposal. | Demand agent could label result a *cross-sectional sales-volume estimate*, never future demand. High risk of meaningless fit/synthetic correlations. Do not promote to operational recommendation. |
| **Replenishment decision** | Current stock, threshold, validated demand horizon, lead time, pack size, supplier constraints, status, policies. | No ML target required; deterministic quantity/approval decision. | Normalize units, stale-data guard, explicit safety stock and caps; explain calculation. | Rule-based service; optionally later optimize with cost/service-level objective if cost and shortage/waste data arrive. | Reorder proposes; Validator independently re-reads and checks. This is a decision/rules problem, not an LLM prediction. |
| **Product categorization** | Product descriptions/catalog taxonomy; optionally images/attributes. | Approved category taxonomy. | Human-reviewed labels and taxonomy normalization. | Rules or supervised text classifier only if unclassified records exist at scale. | Not needed for current file, where category is already supplied except one row. |

For any later supervised model, use a **time-based holdout** once chronological observations exist, not a random row split. Record a naive baseline, model artifact/version, feature schema, training data window, metrics, and inference compatibility. The current UI's sample metrics (`MAE 8.42`, `RMSE 12.18`, `R² 0.946`) are hardcoded presentation values and not verified trained-model results; they must not appear as real performance claims.

### 5.2 ML vs LLM responsibilities

ML estimates a numeric quantity from labeled data and is evaluated statistically. Deterministic business services decide whether a proposal is allowed. An LLM may translate a user's request to a constrained intent schema and explain a validated result, but it should not invent stock facts, quantities, supplier availability, or bypass rules. Validate every LLM-produced request against Pydantic schemas and authorization before any operation.

## 6. Existing frontend analysis

### 6.1 Structure and behavior

The project is React 19 + TypeScript + Vite 8 + Tailwind v4. `Frontend/src/main.tsx` mounts `App` and imports global CSS. There is no router library, API client, state library, test setup, or backend URL configuration in `package.json` or source. Navigation is local React state in one large `App.tsx` component; styling and most UI are embedded in Tailwind utility classes.

Major source files:

- `Frontend/src/App.tsx` — shell/navigation, sample product/agent arrays, overview, inventory, analytics/forecast, replenishment, risk/approval, audit, settings, ask-assistant side panel, local mutations, CSV export, cards/tables/modals/charts.
- `Frontend/src/AgentCommandCenter.tsx` — fully scripted simulated workflow, nodes/edges, stage controls, inspector JSON, event console, approval/replan example.
- `Frontend/src/index.css` — Tailwind import, visual tokens, base styles and motion.
- `Frontend/src/main.tsx` — app mount.
- `Frontend/package.json`, `vite.config.ts`, `tsconfig.json`, `index.html` — build/tooling shell.

No `fetch`, Axios, backend URL, authentication, localStorage, or API service layer exists. State lives in React `useState`; reload resets interactions. Most interactions are client-side filters, toggles, modals, simulated approval changes, notifications, and CSV blob download.

### 6.2 Inventory of demo/static data

| Source in frontend | Data currently simulated or fixed |
|---|---|
| `App.tsx` module-level `products` (9 records) | IDs PRD-001..009, names/categories/suppliers, stock, reorder thresholds/quantity, unit price, demand, status, days to expiry, turnover. No values map to the supplied CSV schema; category taxonomy and sample items differ. |
| `App.tsx` `agents` (6 entries) | Agent names, task descriptions, tool names, status/output strings, e.g. 1,248 products and 42 below threshold. These are demo copy, not live agent state. |
| Overview metrics and charts | Product/inventory values, $48,295/$192,840 sales totals, 12.8% growth, availability, category demand changes, inventory counts, replenish counts, chart point arrays, rolling labels generated from current date. Values do not derive from records. |
| Sales Intelligence | Fixed revenue/units/basket/turnover, category percentages, chart paths, product performance calculations derived from demo `demand` and price. No sale records. |
| Demand Forecasting | Fixed estimator label and model-comparison MAE/RMSE/R² numbers; fixed category share and synthetic comparison chart; `demand` values embedded in product objects. UI itself calls these sample results/not live predictions. |
| Replenishment / Inventory detail | Fixed proposed quantities/statuses; calculation mixes sample demand, on-hand, and buffer. No supplier/order execution. |
| Risks / approvals | Fixed high-risk count/pass rate and policy text; state changes are local. Approval/execution confirmations explicitly say demo only. |
| Audit / notifications | Initial fixed sample events and relative timestamps; user actions append only local records. No persistent workflow logs. |
| Settings/profile/store header | Greenfield Market, STR-001, Alex Sullivan and configuration defaults; forms only notify that changes apply to prototype session. |
| Assistant panel | `runRequest` always returns a fixed supervisor response; does not call LLM or agents. CSV export is generated from demo product state. |
| `AgentCommandCenter.tsx` | Fixed WF-2084 and Organic Whole Milk scenario, inventory/demand/cost quantities, event script, tool outputs, node states, QTY-002/price policy outcomes, approval checkpoint. Uses timers to animate a simulation; explicitly says LOCAL SIMULATION / NO BACKEND. |

### 6.3 Frontend-to-backend mapping

These are proposed mappings; endpoint details follow in §9.

| Frontend screen/component | Current data source / interaction | Required backend functionality | Proposed API |
|---|---|---|---|
| App shell, store picker/header, user/profile, notification bell | Fixed Greenfield Market/STR-001, Alex profile; local panel | Store/user identity, authorized context, notification listing/unread state (only if product wants real accounts/notifications) | `GET /api/v1/stores`, `GET /api/v1/me`, `GET /api/v1/notifications` (optional; auth decision required) |
| Overview dashboard | Fixed metrics, health, sales chart, demand insights, recent activity, replenishment snapshot | Aggregate inventory/sales/recommendation/agent summaries over explicit time range; recent workflow events | `GET /api/v1/dashboard/summary?from=&to=` |
| Inventory list and filters | Nine in-memory products; client search/category/status/supplier/expiry filters | Paginated/filterable products, stock state, categories, suppliers, expiry flags | `GET /api/v1/products`, `GET /api/v1/inventory/summary`, `GET /api/v1/inventory/risks` |
| Product detail modal | In-memory attributes; fabricated inventory history and demand intelligence | Product details, inventory levels/lots, movements, forecast and active proposal | `GET /api/v1/products/{product_id}`, `GET /api/v1/products/{product_id}/movements`, `GET /api/v1/products/{product_id}/forecast`, `GET /api/v1/products/{product_id}/recommendations` |
| Sales Intelligence | Fixed chart and metrics; sales inferred from embedded demand/price | Aggregates from timestamped transaction lines; category/product ranking and period comparisons | `GET /api/v1/analytics/sales/summary`, `GET /api/v1/analytics/sales/trends`, `GET /api/v1/analytics/products/performance` |
| Demand Forecasting | Demo model results and predicted values | Versioned predictions only after training data exists, model metadata, product/category forecast and metrics | `GET /api/v1/forecasts`, `GET /api/v1/forecasts/{product_id}`, `GET /api/v1/models` |
| Replenishment overview/list | Fixed proposals, order state; export from local arrays | Generate/list proposals, detail/reasoning, transition to approve/reject/execute under policy, export | `POST /api/v1/replenishment/proposals`, `GET /api/v1/replenishment/proposals`, `GET /api/v1/replenishment/proposals/{id}`, `POST /api/v1/replenishment/proposals/{id}/approve`, `/reject`, `/execute` |
| Risk & Approvals | Fixed rules/counts, local approve/reject confirmation | Persist approval queue and decisions; independent validator/rule explanations | `GET /api/v1/approvals`, `POST /api/v1/approvals/{id}/decision`, `GET /api/v1/validation-rules` |
| Agent Command Center | Scripted graph, timers, JSON snapshots, events, replan and approval | Create/query workflow, real event stream, typed agent states, approval pause, validation feedback/replan | `POST /api/v1/workflows`, `GET /api/v1/workflows/{id}`, `GET /api/v1/workflows/{id}/events` (SSE), `POST /api/v1/workflows/{id}/resume` |
| Ask GroceryBrain side panel | Fixed response on every prompt; suggested sample prompts | Parse constrained user intent and launch eligible workflow, return status/result; LLM only for request/explanation | `POST /api/v1/assistant/requests`, `GET /api/v1/workflows/{id}` |
| Activity & Audit Logs | Local initial array and appended session changes | Durable append-only workflow/action/audit history with filters and actor/rule attribution | `GET /api/v1/audit-events` |
| Settings | Local-only sample values/forms | Read/update store configuration and policy, versioning and authorization | `GET /api/v1/settings`, `PATCH /api/v1/settings` |
| Report export | Client-side CSV of 9 local rows | Filtered report export based on server query and authorized scope | `GET /api/v1/reports/replenishment.csv` (or POST for complex filters) |

### 6.4 Eventual frontend integration touch points

Preserve visual layout, navigation, hierarchy, CSS and component style. Likely integration points (not changes made now):

- `Frontend/src/App.tsx`: replace `products`, `agents`, `logs`, metrics, static chart data and local approval state with hooks/services; handle loading/error/empty states; maintain current filters and actions; redirect exports to backend reports; assistant sends request and polls/subscribes to workflow; settings persist through APIs.
- `Frontend/src/AgentCommandCenter.tsx`: accept real workflow ID/state; replace timer-driven `eventScript`, static `input`/`output`, mock rules and local approval step with backend workflow snapshots/events/actions; keep graph styling and controls.
- Add a small API client module and typed DTOs under `Frontend/src/` only during the authorized integration phase. `main.tsx` and CSS likely need no changes unless auth/provider setup or new loading-state styling requires them.
- `Frontend/vite.config.ts` may gain a development proxy/environment configuration if desired. Keep production API base configuration out of hardcoded source.

## 7. Proposed backend architecture

### 7.1 Application/API layer

- FastAPI app, router composition, `/api/v1` prefix, service health/readiness endpoints.
- Pydantic schemas at input/output boundaries; never return raw database rows or secrets.
- Central exception handlers with stable error envelope (`code`, `message`, `details`, `request_id`). Validate pagination, filters, date range, quantities, and state transitions.
- Authentication/authorization: unresolved. If multiple users/stores or remotely reachable deployment, require identity provider/JWT validation and store-level authorization before data APIs. Do not use service-role Supabase key in browser. If local single-user demonstration only, document that narrower threat model.
- CORS allowlist from configuration, request IDs, structured logs, and health/readiness distinction. Do not report healthy if required DB/model dependencies are unavailable without indicating degradation.

### 7.2 Service layer

| Service | Responsibility |
|---|---|
| Cohere service | Optional constrained intent extraction and plain-language explanation; model ID/key from settings, timeout, usage/error handling, output validation. Never execute tools from unvalidated text. |
| Supabase repository/service | Typed database operations, transaction/state transitions, row-level access, migrations/schema ownership, pagination. Keep database details out of routers/agents. |
| Ingestion/data quality | CSV schema/version validation, row normalization, category/date/unit checks, duplicate/upsert policy, import preview and reject report; idempotent batch load. |
| Inventory service | Product/list, stock status, expiry risk, inventory movements and as-of state. |
| Sales analytics service | Aggregate persisted transaction facts by product/category/date; current CSV support limited to cross-sectional metrics until sales semantics/history are verified. |
| Forecast service | Feature pipeline, model registry/loading, inference and metadata; must reject unsupported/stale feature data and expose model version/quality. |
| Replenishment service | Deterministic proposal calculation, reason codes, idempotent lifecycle and constraints. |
| Validation/policy service | Independent checks against live product/status/budget/supplier/order state; approval thresholds and rule-version identifiers. |
| Workflow/orchestrator service | Typed workflow state machine, agent task dispatch, retry/replan limits, event persistence, idempotency, human pause/resume. |
| Audit/report service | Append-only events, actor/action/result, CSV export and filters. |

### 7.3 Agent implementation contract

Implement each required agent as a bounded service/class with typed input/output schema, declared read/write capability, timeouts, correlation/workflow ID, structured errors, and trace events. Inventory/Sales Analysis/Demand Prediction are read/computation tasks. Reorder proposes only. Validator is independent of Reorder and must fetch current state again. Manager coordinates but must not modify stock/orders directly. An `Act` tool/service should initially persist only an approved order intent; external supplier submission should remain disabled until integration and owner approval. Persist input/output summaries without credentials or unnecessary sensitive prompt content.

### 7.4 Orchestration recommendation

Use a central deterministic workflow state machine with explicit stage transitions, rather than open-ended peer-to-peer chat. Parallelize Inventory and Sales Analysis; gate Demand Prediction on their required features; then calculate, validate, pause for approval as needed, act, and observe. On rejection, return structured rule feedback to Supervisor and cap replans/attempts; terminal failure must be visible and audited. Store state in Supabase so process restarts do not lose approvals/events. Use a job queue only if workflows need to outlive request timeouts or execute asynchronously at meaningful volume; defer until requirements demand it.

**CrewAI evaluation:** proposal explicitly says CrewAI. Existing backend does not include it. The installed stack can implement the proposed control loop without CrewAI. Before adding it, prototype the flow and compare persistence/resume behavior, deterministic transitions, testing, and observability against the small state machine. Add CrewAI only if it materially reduces complexity while preserving typed validation and no uncontrolled tool execution.

### 7.5 Data flow

```mermaid
flowchart LR
  CSV[CSV review / validated import] --> ING[Ingestion and quality checks]
  ING --> DB[(Supabase / Postgres)]
  UI[React demo UI] --> API[FastAPI /api/v1]
  API --> SVC[Inventory, analytics, reorder, validation services]
  SVC --> DB
  API --> WF[Workflow state machine]
  WF --> AG[Six bounded agent services]
  AG --> ML[Scikit-learn inference]
  AG --> CO[Cohere intent / explanation only]
  WF --> AUD[Events and audit]
  AUD --> DB
  WF --> API
  API --> UI
  WF -->|approval pause| UI
```

## 8. Proposed Supabase/Postgres schema

Schema is a recommendation only; no tables or database resources were created. Use UUID primary keys for operational entities, retain source identifiers as unique external keys only when trustworthy, UTC `timestamptz` for event time, numeric types for money/quantity, check constraints for nonnegative values and allowed status, and tenant/store keys only after tenancy is decided.

| Table | Main columns and types | Keys / constraints / indexes | Purpose |
|---|---|---|---|
| `stores` | `id uuid`, `name text`, `currency char(3)`, `timezone text`, `created_at timestamptz` | PK `id`; validate currency/timezone. | Store context (if confirmed). |
| `profiles` | `id uuid` (auth user), `display_name text`, `created_at timestamptz` | PK/FK to Supabase Auth user. | Human actor/profile. |
| `store_memberships` | `store_id uuid`, `user_id uuid`, `role text` | Composite PK; FKs; role check. | Store-scoped auth if multi-user. |
| `categories` | `id uuid`, `store_id uuid`, `name text`, `external_code text` | Unique normalized category per store. | Canonical taxonomy. |
| `suppliers` | `id uuid`, `store_id uuid`, `name text`, `external_code text`, contact/lead-time fields nullable | Unique external code if supplied; indexes on store/name. | Real suppliers; do not import unique row `supplier_id` as a relational supplier identity without verification. |
| `products` | `id uuid`, `store_id uuid`, `source_product_id text`, `name text`, `category_id uuid`, `supplier_id uuid null`, `unit text`, `unit_price numeric(12,2)`, `unit_cost numeric(12,2) null`, `status text`, `reorder_level numeric`, `reorder_quantity numeric`, `created_at`, `updated_at` | PK, FK category/supplier; unique `(store_id, source_product_id)` when source ID reliable; status check; nonnegative price/threshold; indexes `(store_id,status)`, `(store_id,category_id)`. | Product master. |
| `inventory_lots` | `id uuid`, `store_id uuid`, `product_id uuid`, `lot_code text`, `received_at timestamptz`, `expires_on date`, `quantity_received numeric`, `quantity_on_hand numeric` | FKs; nonnegative check; index `(store_id,product_id,expires_on)`. | Perishable expiry must be lot-level, not one product-wide date. |
| `inventory_movements` | `id uuid`, `store_id uuid`, `product_id uuid`, `lot_id uuid null`, `type text`, `quantity_delta numeric`, `occurred_at timestamptz`, `reference_type text`, `reference_id uuid`, `actor_id uuid null` | FKs/check; index `(store_id,product_id,occurred_at desc)`. | Auditable stock ledger; derive on-hand or reconcile cached balance. |
| `sales_transactions` | `id uuid`, `store_id uuid`, `external_id text`, `occurred_at timestamptz`, `status text`, `created_at` | Unique `(store_id,external_id)` when source ID exists; index `(store_id,occurred_at)`. | Sales receipt/header. |
| `sales_lines` | `id uuid`, `transaction_id uuid`, `product_id uuid`, `quantity numeric`, `unit_price numeric(12,2)`, `discount numeric(12,2)`, `net_amount numeric(12,2)` | FKs, nonnegative checks; indexes `(product_id,transaction_id)`. | Transaction-level demand and revenue facts. |
| `replenishment_proposals` | `id uuid`, `store_id uuid`, `product_id uuid`, `workflow_id uuid null`, `quantity numeric`, `estimated_unit_cost numeric null`, `estimated_total_cost numeric null`, `status text`, `reason jsonb`, `model_version text null`, `policy_version text`, `created_at`, `expires_at` | FKs/status check/nonnegative quantity; indexes `(store_id,status,created_at desc)`, `(product_id,created_at desc)`. | Explainable proposal lifecycle. |
| `purchase_orders` | `id uuid`, `store_id uuid`, `supplier_id uuid`, `proposal_id uuid`, `status text`, `created_by uuid`, `approved_by uuid null`, `submitted_at timestamptz null`, `created_at` | FKs/status check; unique proposal link where one order per accepted proposal; indexes by supplier/status. | Later supplier order persistence; external submission integration remains undecided. |
| `purchase_order_lines` | `id uuid`, `purchase_order_id uuid`, `product_id uuid`, `quantity numeric`, `unit_cost numeric(12,2)` | FKs/check; unique product per order if appropriate. | Order details. |
| `workflows` | `id uuid`, `store_id uuid`, `requested_by uuid`, `intent jsonb`, `status text`, `stage text`, `replan_count int`, `started_at`, `finished_at`, `idempotency_key text` | Status/stage check, `replan_count >= 0`, unique idempotency key scoped by store; indexes `(store_id,started_at desc)`. | Durable workflow lifecycle. |
| `workflow_events` | `id uuid`, `workflow_id uuid`, `agent_name text`, `event_type text`, `stage text`, `input_summary jsonb`, `output_summary jsonb`, `status text`, `error_code text null`, `created_at` | FK, append-only policy; index `(workflow_id,created_at)`. | Agent events and workflow console/audit. |
| `approval_decisions` | `id uuid`, `proposal_id uuid`, `requested_at`, `decided_at`, `decided_by uuid`, `decision text`, `reason text null` | FKs; decision check; index pending by store/date. | Human review trail. |
| `audit_events` | `id uuid`, `store_id uuid`, `actor_type text`, `actor_id uuid null`, `action text`, `entity_type text`, `entity_id uuid`, `before jsonb`, `after jsonb`, `request_id text`, `created_at` | Append-only; index `(store_id,created_at desc)` and entity lookup. | Traceability and investigations. |
| `model_registry` | `id uuid`, `name text`, `version text`, `artifact_uri text`, `feature_schema jsonb`, `training_window jsonb`, `metrics jsonb`, `status text`, `created_at` | Unique `(name,version)`, approved/active state. | Reproducible model deployments. |
| `store_settings` | `store_id uuid`, `settings jsonb`, `version int`, `updated_by uuid`, `updated_at` | PK/FK store; version check. | Configurable thresholds/policy; critical policy may later deserve normalized tables. |

**Relationships:** store → products/categories/suppliers/transactions/workflows/proposals/audit; category and supplier → products; product → lots/movements/sales lines/proposals; transaction → lines; workflow → events/proposals; proposal → approval/order; order → lines; model version → forecast metadata/proposals.

### 8.1 CSV import plan

1. Keep the supplied CSV as source input; do not insert directly into production tables on first pass.
2. Add an import preview/report: expected 16 columns, 990 rows, column-level types, duplicate key report, one missing category, date chronology anomalies, category/status normalization, and semantic questions. Preserve the source row and file checksum/import ID.
3. Resolve units, currency, date semantics, supplier identity, and `sales_volume` horizon with project owner/source documentation. Reject or quarantine rows that violate selected rules; do not silently invent dates or supplier merges.
4. Map `product_id` to source external product ID if confirmed; map current-stock snapshot to initial inventory balance/movement, not to a fabricated series of transactions. Map reorder fields into product policy only after confirming that `reorder_quantity` means order amount. Product-wide expiration date must not be treated as lot expiry unless source semantics confirm it.
5. Normalize categories and supplier identity only with approved reference mapping. Since all supplier IDs are unique, do not imply that they identify shared suppliers.
6. Run dry-run counts, then an idempotent upsert/import transaction with a reversible import batch marker and post-import reconciliation. No database mutation is authorized in this analysis phase.
7. Persist future sales as transaction headers/lines and stock changes as movements/receipts so valid analytics and demand history accrue.

## 9. Proposed API endpoints

All paths below are proposals under `/api/v1`. Requests and responses are JSON unless marked SSE/CSV. Common responses should be typed; errors use a stable error envelope. IDs are illustrative. Auth requirements remain unresolved.

| Method | Endpoint | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/health` | Process liveness | none | `{status}` |
| GET | `/ready` | Dependency readiness | none | `{status, dependencies}` |
| GET | `/dashboard/summary` | Dashboard metrics/series/recent events | `from`, `to`, optional `store_id` | totals, stock buckets, time series, demand/replenishment summary, recent events; include data freshness. |
| GET | `/products` | Search/filter/paginate inventory | `q`, `category_id`, `status`, `supplier_id`, `below_reorder`, `expiring_before`, `limit`, `cursor` | `{items, next_cursor, total?}` with product and stock summary. |
| POST | `/products` | Create product | product fields | validated product. |
| GET | `/products/{product_id}` | Product details | none | master data, stock, policy, latest forecast/proposal references. |
| PATCH | `/products/{product_id}` | Update master/policy | partial fields | updated product/version. |
| GET | `/products/{product_id}/movements` | Inventory history | `from`, `to`, `cursor` | movement list and balance context. |
| GET | `/inventory/summary` | Stock health KPIs | category/status filters | counts, availability definitions, value only if cost basis known. |
| GET | `/inventory/risks` | Below-threshold/expiry/status risks | `as_of`, filters | typed risk records/reason codes. |
| POST | `/inventory/movements` | Record receipt/adjustment/sale movement | product/lot/type/quantity/reference | created movement and reconciled balance; idempotency required. |
| GET | `/analytics/sales/summary` | Sales KPIs | `from`, `to`, group-by | revenue/units/transaction counts, currency and definitions. |
| GET | `/analytics/sales/trends` | Chart time series | `from`, `to`, `granularity`, filters | dated buckets; require transaction history. |
| GET | `/analytics/products/performance` | Product/category ranking | time window, sort, filters | units/revenue/turnover ranking with definition. |
| POST | `/forecasts` | Generate forecast batch | horizon, product IDs/category, optional model version | job/forecast IDs and status; only once valid model is deployed. |
| GET | `/forecasts` | Query forecast output | `product_id`, horizon, `as_of` | estimate, horizon, model version, generated time, quality metadata. |
| GET | `/forecasts/{product_id}` | Product forecast | horizon | dated points when supported, otherwise explicitly cross-sectional estimate. |
| GET | `/models` | List model versions and metrics | optional status/name | model/version/features/metrics/active status. |
| POST | `/replenishment/proposals` | Calculate candidate proposals | product filters, `as_of`, policy version, dry-run flag | proposal list with quantity calculation, reason and approval requirement. |
| GET | `/replenishment/proposals` | List/filter proposals | status, product, date, cursor | paginated proposals. |
| GET | `/replenishment/proposals/{proposal_id}` | Proposal detail | none | inputs snapshot, calculation, validation results and lifecycle. |
| POST | `/replenishment/proposals/{proposal_id}/approve` | Approve proposal | expected version, reason | updated proposal/decision; actor from auth. |
| POST | `/replenishment/proposals/{proposal_id}/reject` | Reject and request replan | reason, expected version | decision and workflow continuation status. |
| POST | `/replenishment/proposals/{proposal_id}/execute` | Record/submit approved order | idempotency key, expected version | order intent/status; external supplier transmission disabled until integration approved. |
| GET | `/approvals` | Approval queue | status, cursor | pending decisions and rationale. |
| POST | `/approvals/{approval_id}/decision` | Human decision | approve/reject, reason, expected version | decision and workflow status. |
| GET | `/validation-rules` | Explain active guardrails | none | rule IDs, policy version, thresholds. |
| POST | `/workflows` | Start user-requested operation | typed intent, idempotency key | workflow ID/status/stage. |
| GET | `/workflows/{workflow_id}` | Query workflow | none | current state, stage, replan count, result/approval pause. |
| GET | `/workflows/{workflow_id}/events` | Stream UI console | `Last-Event-ID` | SSE typed events. |
| POST | `/workflows/{workflow_id}/resume` | Resume after approval/retry | decision/reference | workflow status. |
| POST | `/assistant/requests` | Parse natural-language ask | `{message, context}` | validated intent and workflow ID or clarification question. |
| GET | `/audit-events` | Search action history | date, agent, entity, status, cursor | append-only events. |
| GET | `/reports/replenishment.csv` | Export report | same filters as proposal list | CSV attachment. |
| GET/PATCH | `/settings` | Read/update thresholds and UI settings | settings; PATCH includes expected version | settings/version; permission checked. |
| GET | `/notifications` | Optional notification feed | cursor/unread filter | notifications. |

Do not create endpoints for features until the relevant source data and product policy exist. Consider API idempotency and optimistic version checks for decisions and action endpoints.

## 10. Additional dependencies

Existing `Backend/requirements.txt` lists FastAPI, Uvicorn, python-dotenv, Pydantic Settings, Cohere, Supabase, Pandas, NumPy, scikit-learn, and HTTPX. The preinstalled environment was inspected during Phase 1; those packages were present there. No dependency was installed in this planning phase.

| Candidate | Purpose/component | Essential? | Existing alternative / note |
|---|---|---|---|
| CrewAI | Proposal-named agents and Flow orchestration. | **Optional pending evaluation**, despite explicit proposal preference. | Deterministic Python state machine is sufficient for current bounded seven-stage flow; compare persistence/replan/observability before adding. |
| `pytest` + `httpx` test extras | Unit/API tests; HTTPX is already in requirements and FastAPI TestClient depends on compatible test tooling. | Essential for maintainable implementation; confirm `pytest`/Starlette-compatible versions. | No test framework currently listed. TestClient attempt in Phase 1 stalled; validate runtime setup separately. |
| Alembic | Versioned relational schema migrations. | Recommended if schema is managed through SQLAlchemy migration workflow. | Supabase SQL migrations/CLI may be the chosen alternative; choose one owner of migrations. Neither should duplicate schema authority. |
| `supabase` CLI | Local migrations, type generation, seed and deploy workflow. | Optional development tooling. | SQL migrations via chosen repository workflow; CLI isn't a Python runtime dependency. |
| SQLAlchemy / asyncpg | Rich repository layer and DB-level transactions. | Optional. | Supabase Python client is already present and can provide CRUD; PostgreSQL RPC/SQL may be needed for atomic multi-row operations. Avoid adding ORM unless it solves concrete transaction/query needs. |
| `joblib` | Persist scikit-learn artifacts. | Recommended for local model artifacts if registry is file/object based. | Often installed transitively with scikit-learn; verify direct dependency and pin it explicitly if application imports it. Supabase Storage or object store can hold artifacts. |
| `python-multipart` | File upload endpoint for future CSV import UI. | Optional until upload endpoint is implemented. | Current dataset can be loaded by controlled CLI/job without HTTP upload. |
| `sse-starlette` | Server-sent event workflow stream. | Optional. | FastAPI/Starlette streaming response can implement SSE; add only if ergonomics/disconnect handling need it. WebSockets are not required by current UI. |
| `structlog` or standard logging JSON formatter | Structured correlated logs. | Optional. | Python standard logging is adequate; avoid library absent a logging platform requirement. |
| `tenacity` | Bounded retries for transient external calls. | Optional. | Small explicit retry logic can suffice; retries must be idempotent and never repeat order execution. |

No frontend HTTP library is installed; native `fetch` is enough for the eventual small API client. No chart library is needed for data integration because charts are SVG/CSS now, unless chart requirements expand.

## 11. Recommended backend directory structure

Build gradually and preserve current `app/core/config.py`, `app/main.py`, `app/services`, and `app/schemas` where appropriate. There are currently empty `agents`, `api/routes`, `db`, `integrations`, and `ml` placeholders; avoid retaining two competing locations for the same Cohere/Supabase clients (`integrations/` and `services/`).

```text
Backend/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── deps.py                 # shared auth/store/request dependencies
│   │   └── v1/
│   │       ├── router.py
│   │       └── routes/             # dashboard, products, inventory, sales,
│   │                               # forecasts, workflows, proposals, audit
│   ├── core/
│   │   ├── config.py
│   │   ├── errors.py
│   │   ├── logging.py
│   │   └── security.py             # only if auth is chosen
│   ├── schemas/                    # API inputs/outputs and domain DTOs
│   ├── models/                     # persistence models only if ORM chosen
│   ├── repositories/               # Supabase/Postgres data access
│   ├── services/                   # inventory, analytics, reorder, validation,
│   │                               # Cohere, ingestion, reports
│   ├── agents/                     # six bounded agent implementations/contracts
│   ├── orchestration/              # workflow state machine, state, transitions
│   ├── tools/                      # explicit allowlisted agent tools
│   ├── ml/
│   │   ├── data.py
│   │   ├── features.py
│   │   ├── train.py
│   │   ├── registry.py
│   │   └── inference.py
│   └── db/                         # client and migration/bootstrap integration
├── migrations/                     # one selected migration owner
├── scripts/                        # dry-run import/maintenance CLI
├── tests/
│   ├── unit/
│   ├── integration/
│   └── api/
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

`services/` owns business operations; `repositories/` owns persistence queries; `agents/` coordinate through typed service/tool contracts; `orchestration/` owns durable states/transitions; `tools/` are narrow capability wrappers; `ml/` owns reproducible feature/training/inference workflow; `api/` handles HTTP only. Do not create a file per trivial helper.

## 12. Phased implementation roadmap

This is a recommended sequence; nothing below has been implemented in this planning phase.

| Phase | Objective / modules | Dependencies | Functionality and tests | Prerequisites / dependencies |
|---|---|---|---|---|
| 0. Decisions and data contract | Document units, status semantics, date fields, sales-volume horizon, price/currency, supplier identity, store/auth scope, approval/execution policy. | None. | Data dictionary; example requests/responses; approved category/status mapping; threat model. | Required before schema and ML targets. |
| 1. Database and schema | Supabase migrations, repositories, typed schemas, RLS/auth decision. | Supabase/Postgres, migration owner, possibly CLI/Alembic. | Migration up/down or reset tests in local project; constraints, RLS, repository tests. | Phase 0. No production changes without separate approval. |
| 2. Ingestion and reconciliation | Dry-run CSV parser/quality report and idempotent import script; product/category/supplier/inventory mapping. | Pandas; repository. | Tests for missing category, invalid dates, duplicate IDs, repeated names, date order, import idempotency and counts. | Phase 0/1. Quarantine anomalies; no synthetic history. |
| 3. Read APIs and UI-backed analytics | Product/inventory endpoints, dashboard summary, sales aggregates only where valid. | API schemas, DB read repositories. | API tests for filtering/pagination, calculations, stale/missing values, authorization and response contracts. | Phase 1/2. Frontend contract agreed. |
| 4. Deterministic replenishment + validation | Inventory risk rules, quantity calculator, proposal lifecycle, approval guardrails. | Valid stock, threshold, unit/cost and policy semantics; persistence. | Scenario tests for all proposal cases, concurrency/idempotency, independent revalidation, no action when status invalid, approval audit. | Phases 1–3; no supplier submission initially. |
| 5. Sales transaction capture and ML data foundation | Persist transaction lines, stock movements, validated daily product facts; feature/data-quality pipeline. | POS/source integration or approved seed/history; schema. | Reconciliation, time-zone/calendar, stockout-censoring and temporal split tests; baseline report. | New valid time series required; CSV alone insufficient. |
| 6. ML training and inference | Train candidates only after target/horizon and history approved; registry and inference API/service. | Phase 5; scikit-learn; artifact storage choice. | Temporal holdout, baseline comparison, MAE/RMSE/R², reproducibility, feature leakage and drift checks. | Sufficient trustworthy date-grained history and model acceptance thresholds. |
| 7. Agent tools and six bounded agents | Implement Inventory, Sales, Demand, Reorder, Validator, Supervisor contracts/tools. | Phases 2–6 as applicable; typed schemas; policies. | Each agent's input/output, read/write boundaries, timeout/error/invalid-output tests; LLM mocked in tests. | Services stable; ML optional until phase 6. |
| 8. Workflow orchestration, audit, human pause/resume | Seven-stage graph, durable state, parallel analysis, retry/replan cap, approval checkpoint, events. | Agent services, DB workflow/event schema. Evaluate CrewAI Flow vs explicit Python state machine. | Deterministic replay, crash/resume, duplicate event/idempotency, rejected proposal replan, audit completeness. | Phase 7; human approval UI contract. |
| 9. API integration | Versioned endpoints, auth/store scope, SSE/polling, reports/errors/CORS. | API/service/workflow stable; auth decision. | Contract/integration tests, access-control tests, schema snapshots, rate/timeout checks. | Phases 3, 4, 8. |
| 10. Frontend synchronization | Wire `App.tsx`, `AgentCommandCenter.tsx`, API DTO client, preserve current UI. | Stable API contracts and dev/prod base URL/auth decisions. | UI integration tests for loading/error/empty states, filtering, approval, workflow pause/replan and export. | Phase 9. Keep visual baseline. |
| 11. End-to-end hardening and demo | Scenario suite, observability, deployment and recovery. | Prior phases and deployment target. | Full scenario acceptance, secrets/RLS review, startup/readiness, backups, retry/action idempotency, latency and demo rehearsal. | Deployment/manual credentials/project access. |

**Can proceed independently:** API schema drafting, source-data dictionary questions, deterministic pure-function rule design, frontend DTO mapping, evaluation scenario authoring. **Requires dependencies:** database writes depend on schema and semantics; real analytics depend on sales history; forecasting depends on dated target data; agent workflow depends on stable services and tools; frontend synchronization depends on stable API contracts and auth behavior; real purchase-order execution depends on supplier integration and explicit authorization.

## 13. Risks, ambiguities, and decisions for review

| Question/risk | Evidence / impact | Decision needed |
|---|---|---|
| Is the supplied CSV authoritative, synthetic, or demonstration-only? | IDs, supplier IDs, and warehouse addresses are unique per row; metrics are bounded and weakly correlated. | Confirm source provenance and intended operational use. |
| What is `sales_volume` and its period/unit? | One number per product, no event date. | Define units and observation horizon or provide transaction history. |
| What does each date mean and why are date orderings contradictory? | 475 received-after-last-order; 503 last-order-after-expiry rows. | Confirm source schema; quarantine or correct records before expiry logic/ML. |
| What currency and meaning does `unit_price` have? | USD is shown in frontend but CSV provides no currency and no cost field. | Choose store currency and selling/cost semantics; do not compute order budget from selling price. |
| Supplier and warehouse entity mapping? | Every supplier ID and warehouse string is unique. | Provide real keys/reference tables and supplier lead-time/availability source. |
| Safety stock, order quantity, pack sizes, lead time, expiry policy? | Not in proposal/CSV; current UI hardcodes formulas and limits. | Approve formulas, caps, FEFO handling, and category-specific constraints. |
| What precisely qualifies as high risk and who approves? | Proposal only says selected high-risk actions; UI demo imposes sample thresholds. | Define risk score/rule thresholds, roles, escalation, expiry/timeout behavior. |
| Does “Act” mean a recorded order or supplier transmission? | Proposal says acts; no external supplier integration is named. | Begin with approved internal order intent; specify supplier/channel and manual safeguards before live transmission. |
| Is CrewAI mandatory? | Proposal says “we will build this with CrewAI”; backend requirements omit it and no implementation exists. | Decide whether it is a course/project constraint or a preferred tool; allow a bounded evaluation spike. |
| What are auth/tenancy requirements? | No proposal specification; UI shows one store/admin. | Confirm local demo vs multiple stores/users, identity provider, roles, RLS. |
| Forecast target, horizon, minimum history, acceptance threshold? | No dated demand labels; frontend presents fabricated metrics. | Define target/horizon and model acceptance only after obtaining history. |
| “Sales trend” and revenue data source? | No dated sales transactions or returns/discounts. | Provide POS export/integration and definitions. |
| UI category/product demo mismatch | Nine UI products/metrics do not map to 990 CSV records and taxonomy differs. | Decide whether to retain demo fixtures in a clearly labeled showcase mode while API integration is staged. |
| Notifications, scheduled automation, reporting cadence | Frontend has notification panel and export, but proposal has no delivery channels/scheduler. | Confirm in-app-only vs email/SMS and scheduling rules. |

## 14. Current foundation and verification notes

The committed Phase 1 backend foundation is commit `4abe59c` (`Initialized backend`). It contains FastAPI entry point, Pydantic Settings, Cohere and Supabase service client modules, and existing empty package placeholders. `.env` is ignored and was not included in the commit. The project currently has both empty `app/integrations/` client placeholders and populated `app/services/` clients; consolidate ownership during a future authorized implementation rather than keeping duplicate client paths.

The Phase 1 verification confirmed settings and both SDK client constructors import, and Uvicorn logged successful startup. TestClient did not return within the observed timeout, and sandbox socket policy prevented localhost route requests, so route responses remain unverified. That is an outstanding environment-specific verification item before building API integrations.

For this analysis, the full two-page proposal was visually rendered and reviewed. The CSV was read and profiled locally. Frontend source files were read without modification. Git status after the backend commit shows only the supplied PDF and CSV as untracked before this report; frontend and backend working trees were clean. The report itself is the only new deliverable from Phase 2.
