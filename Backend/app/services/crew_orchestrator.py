"""Authenticated bounded execution for the sequential GroceryBrain crew."""

from time import monotonic
from typing import Callable

from app.core.security import CurrentUser
from app.schemas.core import Role
from app.schemas.crew import (
    DecisionTaskOutput,
    ForecastingTaskOutput,
    GroceryCrewRequest,
    GroceryWorkflowResult,
    InventoryTaskOutput,
    ProcurementTaskOutput,
    SalesAnalysisTaskOutput,
    ValidationTaskOutput,
)
from app.tasks.grocery_workflow import create_grocery_task_registry
from app.crews.grocery_crew import GroceryCrewFactory
from app.tools import business_tools
from app.services.crewai_task_events import task_event_scope


WORKFLOW_TIMEOUT_SECONDS = 300


class CrewOrchestrationError(RuntimeError):
    """Safe workflow error with no upstream credential or provider detail."""


class WorkflowBlockedError(CrewOrchestrationError):
    """A required task output failed validation; downstream tasks were stopped."""


ProgressCallback = Callable[[str, GroceryWorkflowResult], None]


class CrewOrchestrator:
    """Run only as the authenticated user, using that user's request-scoped DB client."""

    def __init__(self, task_registry=None, crew_factory: GroceryCrewFactory | None = None) -> None:
        self.task_registry = task_registry if task_registry is not None else create_grocery_task_registry()
        self.crew_factory = crew_factory or GroceryCrewFactory()

    def run(
        self,
        user: CurrentUser,
        request: GroceryCrewRequest,
        progress: ProgressCallback | None = None,
        task_lifecycle: Callable[[str, str], None] | None = None,
    ) -> GroceryWorkflowResult:
        if user.role not in {Role.ADMIN, Role.MANAGER, Role.STAFF}:
            raise PermissionError("Authenticated GroceryBrain role required")
        if user.db_client is None:
            raise PermissionError("Authenticated user database context required")

        deadline = monotonic() + WORKFLOW_TIMEOUT_SECONDS
        completed: dict[str, object] = {}
        fields_by_task = {
            "inventory_review": "inventory",
            "sales_review": "sales_analysis",
            "demand_forecast": "forecasting",
            "replenishment_decision": "decision",
            "recommendation_validation": "validation",
            "procurement_preparation": "procurement",
        }

        def accept_output(task_key: str, output: object) -> None:
            if monotonic() > deadline:
                raise WorkflowBlockedError("Workflow execution exceeded its time limit")
            try:
                self._validate_stage(task_key, output, request, user, completed)
            except WorkflowBlockedError:
                if task_lifecycle is not None:
                    task_lifecycle(task_key, "blocked")
                raise
            except Exception:
                if task_lifecycle is not None:
                    task_lifecycle(task_key, "blocked")
                raise WorkflowBlockedError(
                    "A task result failed validation; downstream work was stopped"
                ) from None
            completed[task_key] = output
            partial = GroceryWorkflowResult.model_validate({
                fields_by_task[key]: value for key, value in completed.items()
            })
            # Persistence failures remain execution failures, not business-validation blocks.
            if progress is not None:
                progress(task_key, partial)

        try:
            crew = self.crew_factory.build(
                self.task_registry,
                user,
                task_output_callback=accept_output,
                deadline=deadline,
            )
            tasks = getattr(crew, "tasks", None)
            if task_lifecycle is None or tasks is None:
                crew.kickoff(inputs=request.model_dump(mode="json"))
            else:
                event_scope = task_event_scope(tasks, [spec.key for spec in self.task_registry.specs], task_lifecycle)
                with event_scope:
                    crew.kickoff(inputs=request.model_dump(mode="json"))
                if event_scope.errors:
                    raise CrewOrchestrationError("Workflow task state could not be persisted") from None
        except (WorkflowBlockedError, PermissionError):
            raise
        except Exception:
            raise CrewOrchestrationError("GroceryBrain workflow execution failed") from None

        if len(completed) != 6:
            raise WorkflowBlockedError("Workflow ended before all required task results were produced")
        return GroceryWorkflowResult.model_validate({
            fields_by_task[key]: value for key, value in completed.items()
        })

    @staticmethod
    def _validate_stage(task_key, output, request, user, completed) -> None:
        requested = set(request.product_ids)
        if task_key == "inventory_review":
            if not isinstance(output, InventoryTaskOutput):
                raise ValueError
            found = [row.product_id for row in output.products]
            missing = output.unavailable_product_ids
            if len(found) != len(set(found)) or len(missing) != len(set(missing)):
                raise ValueError
            if set(found) & set(missing) or set(found) | set(missing) != requested:
                raise ValueError
        elif task_key == "sales_review":
            if not isinstance(output, SalesAnalysisTaskOutput):
                raise ValueError
            if not {row.product_id for row in output.products} <= requested:
                raise ValueError
        elif task_key == "demand_forecast":
            if not isinstance(output, ForecastingTaskOutput):
                raise ValueError
            product_ids = [row.product_id for row in output.products]
            if len(product_ids) != len(set(product_ids)) or set(product_ids) != requested:
                raise ValueError
        elif task_key == "replenishment_decision":
            if not isinstance(output, DecisionTaskOutput):
                raise ValueError
            inventory = completed.get("inventory_review")
            if not isinstance(inventory, InventoryTaskOutput):
                raise ValueError
            available = {row.product_id for row in inventory.products}
            proposed = {row.product_id for row in output.proposals}
            no_replenishment = set(output.no_replenishment_product_ids)
            if proposed | no_replenishment != available or proposed & no_replenishment:
                raise ValueError
        elif task_key == "recommendation_validation":
            if not isinstance(output, ValidationTaskOutput):
                raise ValueError
            decision = completed.get("replenishment_decision")
            if not isinstance(decision, DecisionTaskOutput):
                raise ValueError
            proposals = {proposal.product_id: proposal for proposal in decision.proposals}
            results = {result.product_id: result for result in output.results}
            if set(results) != set(proposals):
                raise ValueError
            # Independently confirm every LLM-reported validation via the existing
            # deterministic Phase 3 service and this user's scoped repository.
            for product_id, proposal in proposals.items():
                actual = business_tools.recommendation_validation_tool(
                    user,
                    product_id,
                    {
                        "recommended_quantity": proposal.recommended_quantity,
                        "requires_approval": True,
                    },
                )
                if not actual["valid"] or not results[product_id].valid:
                    raise WorkflowBlockedError(
                        "A replenishment proposal failed deterministic validation; procurement preparation was stopped"
                    )
        elif task_key == "procurement_preparation":
            if not isinstance(output, ProcurementTaskOutput):
                raise ValueError
            decision = completed.get("replenishment_decision")
            validation = completed.get("recommendation_validation")
            if not isinstance(decision, DecisionTaskOutput) or not isinstance(validation, ValidationTaskOutput):
                raise ValueError
            expected = {proposal.product_id for proposal in decision.proposals}
            approved_for_preparation = {item.product_id for item in output.preparations}
            all_valid = {item.product_id for item in validation.results if item.valid}
            if expected != approved_for_preparation or expected != all_valid:
                raise ValueError
        else:
            raise ValueError
