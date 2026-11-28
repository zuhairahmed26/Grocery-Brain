"""Six-task sequential GroceryBrain workflow definition (not execution-enabled)."""

from app.schemas.crew import (
    DecisionTaskOutput,
    ForecastingTaskOutput,
    InventoryTaskOutput,
    ProcurementTaskOutput,
    SalesAnalysisTaskOutput,
    ValidationTaskOutput,
)
from app.tasks.registry import TaskRegistry, TaskSpec


WORKFLOW_TASK_SPECS = (
    TaskSpec(
        key="inventory_review",
        agent_key="inventory",
        description=(
            "For each requested product_id, use only the authenticated inventory tools. "
            "Report stock, reorder threshold/quantity, source status, and unavailable products. "
            "Do not infer missing values. Mark data_available false when none can be retrieved."
        ),
        expected_output="InventoryTaskOutput JSON with explicit availability and validated product rows.",
        output_model=InventoryTaskOutput,
    ),
    TaskSpec(
        key="sales_review",
        agent_key="sales_analysis",
        description=(
            "Analyze historical sales for requested products using the authorized sales tool. "
            "Describe only observed patterns; do not claim seasonality without dated evidence. "
            "An empty result is data_available false with an empty products list and a quality note."
        ),
        expected_output="SalesAnalysisTaskOutput JSON with product summaries and quality notes.",
        output_model=SalesAnalysisTaskOutput,
    ),
    TaskSpec(
        key="demand_forecast",
        agent_key="forecasting",
        description=(
            "Use the existing Phase 3 demand prediction tool for requested products. "
            "Report only the returned prediction, supported horizon/methodology, and limitation. "
            "If the baseline cannot produce a prediction, set forecast_available false and explain why."
        ),
        expected_output="ForecastingTaskOutput JSON; never invent confidence or forecast metrics.",
        output_model=ForecastingTaskOutput,
        context_keys=("sales_review",),
    ),
    TaskSpec(
        key="replenishment_decision",
        agent_key="decision",
        description=(
            "Combine inventory_review, sales_review, and demand_forecast. Call the deterministic "
            "reorder calculation for candidate products. Return proposals only with status "
            "pending_validation; do not persist recommendations or create/execute purchase orders. "
            "Use the product_id as the run-local proposal_id, and return at most one proposal per "
            "product. Use no forecast only when the Phase 3 calculation supports the documented fallback."
        ),
        expected_output="DecisionTaskOutput JSON with deterministic quantities and supporting rationale.",
        output_model=DecisionTaskOutput,
        context_keys=("inventory_review", "sales_review", "demand_forecast"),
    ),
    TaskSpec(
        key="recommendation_validation",
        agent_key="validation",
        description=(
            "Validate each replenishment proposal against current inventory and the deterministic "
            "Phase 3 recommendation validator. Report findings and corrections. Do not turn an "
            "invalid proposal into a valid one by rewriting its quantity. Reference every result by "
            "proposal_id and product_id from the decision output."
        ),
        expected_output="ValidationTaskOutput JSON with one explicit result per proposed product.",
        output_model=ValidationTaskOutput,
        context_keys=("inventory_review", "replenishment_decision"),
    ),
    TaskSpec(
        key="procurement_preparation",
        agent_key="procurement",
        description=(
            "Prepare information only for proposals marked valid by recommendation_validation. "
            "Do not create database records, approve, reject, or execute purchase orders. Mark every "
            "preparation approval_required true and execution_eligible false for human review. "
            "Preserve the validated proposal_id and product_id."
        ),
        expected_output="ProcurementTaskOutput JSON containing approval-gated preparation information only.",
        output_model=ProcurementTaskOutput,
        context_keys=("replenishment_decision", "recommendation_validation"),
    ),
)


def create_grocery_task_registry() -> TaskRegistry:
    """Return the six ordered workflow definitions without invoking any agent."""
    registry = TaskRegistry()
    for spec in WORKFLOW_TASK_SPECS:
        registry.register(spec)
    return registry
