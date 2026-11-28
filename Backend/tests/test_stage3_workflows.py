"""Focused Stage 3 execution/API tests; all LLM, DB, and supplier I/O is mocked."""

import unittest
from datetime import datetime, timezone
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.core.security import CurrentUser
from app.crews.grocery_crew import GroceryCrewFactory
from app.schemas.core import Role
from app.schemas.crew import (
    DecisionTaskOutput,
    ForecastingTaskOutput,
    GroceryCrewRequest,
    InventoryProductResult,
    InventoryTaskOutput,
    ProcurementTaskOutput,
    ProductForecastResult,
    ProposalValidationResult,
    ReplenishmentProposal,
    SalesAnalysisTaskOutput,
    ValidationTaskOutput,
    WorkflowRunView,
)
from app.services.crew_orchestrator import CrewOrchestrator, WorkflowBlockedError
from app.services.workflow_runs import WorkflowRunService, WorkflowRunStore
from app.tasks.grocery_workflow import WORKFLOW_TASK_SPECS
from app.tasks.grocery_workflow import create_grocery_task_registry


def valid_stage_outputs(with_proposal=False):
    proposal = ReplenishmentProposal(
        proposal_id="SKU1", product_id="SKU1", current_stock=1, reorder_level=4,
        predicted_demand=None, recommended_quantity=4,
        reasoning=["Existing deterministic reorder calculation proposal."],
    )
    return [
        ("inventory_review", InventoryTaskOutput(
            data_available=True,
            products=[InventoryProductResult(
                product_id="SKU1", current_stock=1, reorder_level=4, reorder_quantity=4,
                status="Active", below_reorder_level=True,
            )],
            unavailable_product_ids=[], validation_notes=[],
        )),
        ("sales_review", SalesAnalysisTaskOutput(
            data_available=False, products=[], data_quality_observations=["No sales rows were returned."]
        )),
        ("demand_forecast", ForecastingTaskOutput(
            products=[ProductForecastResult(
                product_id="SKU1", forecast_available=False,
                limitation="Current baseline has insufficient history and no production horizon.",
            )],
            methodology="Phase 3 training-mean baseline; no usable forecast available.",
        )),
        ("replenishment_decision", DecisionTaskOutput(
            proposals=[proposal] if with_proposal else [],
            no_replenishment_product_ids=[] if with_proposal else ["SKU1"],
        )),
        ("recommendation_validation", ValidationTaskOutput(
            results=[ProposalValidationResult(
                proposal_id="SKU1", product_id="SKU1", valid=True,
                findings=[], required_corrections=[],
            )] if with_proposal else [],
        )),
        ("procurement_preparation", ProcurementTaskOutput(
            preparations=[], awaiting_human_approval=False,
        )),
    ]


class SimulatedCrew:
    def __init__(self, callback, outputs):
        self.callback = callback
        self.outputs = outputs
        self.executed = []

    def kickoff(self, inputs):
        self.inputs = inputs
        for key, output in self.outputs:
            self.executed.append(key)
            self.callback(key, output)
        return object()


class SimulatedFactory:
    def __init__(self, outputs):
        self.outputs = outputs
        self.crew = None

    def build(self, registry, user, task_output_callback, deadline):
        self.crew = SimulatedCrew(task_output_callback, self.outputs)
        return self.crew


class OrchestratorExecutionTests(unittest.TestCase):
    def setUp(self):
        self.user = CurrentUser("user-1", None, Role.MANAGER, db_client=object(),
                                access_token="not-an-llm-input")
        self.request = GroceryCrewRequest(product_ids=["SKU1"])

    def test_executes_six_typed_tasks_in_order_and_emits_progress(self):
        factory = SimulatedFactory(valid_stage_outputs())
        orchestrator = CrewOrchestrator(crew_factory=factory)
        progress = []
        result = orchestrator.run(self.user, self.request,
                                  progress=lambda key, partial: progress.append((key, partial)))
        expected_order = [spec.key for spec in WORKFLOW_TASK_SPECS]
        self.assertEqual(factory.crew.executed, expected_order)
        self.assertEqual(factory.crew.inputs, {"product_ids": ["SKU1"]})
        self.assertNotIn("not-an-llm-input", repr(self.user))
        self.assertEqual([item[0] for item in progress], expected_order)
        self.assertIsNotNone(result.procurement)
        self.assertEqual(result.decision.no_replenishment_product_ids, ["SKU1"])

    def test_factory_constructs_sequential_crew_with_validating_task_callbacks(self):
        from crewai import LLM, Crew, Process

        factory = GroceryCrewFactory(
            llm_factory=lambda: LLM(model="openai/gpt-4o-mini", api_key="test-only-unused")
        )
        reports = []
        crew = factory.build(
            create_grocery_task_registry(), self.user,
            task_output_callback=lambda key, output: reports.append((key, output)),
            deadline=monotonic() + 60,
        )
        self.assertIsInstance(crew, Crew)
        self.assertEqual(crew.process, Process.sequential)
        self.assertEqual(len(crew.tasks), 6)
        self.assertTrue(all(task.callback is not None for task in crew.tasks))
        # Exercise the factory's output parser only; do not call kickoff/Cohere.
        task_output = SimpleNamespace(
            pydantic=valid_stage_outputs()[0][1], raw=valid_stage_outputs()[0][1].model_dump_json()
        )
        crew.tasks[0].callback(task_output)
        self.assertEqual(reports[0][0], "inventory_review")

    def test_deterministic_validation_blocks_procurement_on_invalid_proposal(self):
        outputs = valid_stage_outputs(with_proposal=True)[:-1]
        outputs[-1] = ("recommendation_validation", ValidationTaskOutput(results=[
            ProposalValidationResult(
                proposal_id="SKU1", product_id="SKU1", valid=False,
                findings=["Supplier missing"], required_corrections=["Assign supplier"],
            )
        ]))
        factory = SimulatedFactory(outputs + valid_stage_outputs()[-1:])
        orchestrator = CrewOrchestrator(crew_factory=factory)
        with patch("app.services.crew_orchestrator.business_tools.recommendation_validation_tool",
                   return_value={"valid": False, "issues": ["Supplier missing"]}):
            with self.assertRaises(WorkflowBlockedError):
                orchestrator.run(self.user, self.request)
        self.assertNotIn("procurement_preparation", factory.crew.executed)

    def test_llm_cannot_mark_deterministically_invalid_proposal_valid(self):
        outputs = valid_stage_outputs(with_proposal=True)
        factory = SimulatedFactory(outputs)
        with patch("app.services.crew_orchestrator.business_tools.recommendation_validation_tool",
                   return_value={"valid": False, "issues": ["Supplier missing"]}):
            with self.assertRaises(WorkflowBlockedError):
                CrewOrchestrator(crew_factory=factory).run(self.user, self.request)
        self.assertNotIn("procurement_preparation", factory.crew.executed)


class WorkflowRunStatusTests(unittest.TestCase):
    def test_run_status_is_owner_scoped_and_terminal_timestamps_are_set(self):
        outputs = valid_stage_outputs()
        factory = SimulatedFactory(outputs)
        orchestrator = CrewOrchestrator(crew_factory=factory)
        store = WorkflowRunStore()
        service = WorkflowRunService(orchestrator=orchestrator, store=store)
        owner = CurrentUser("user-owner", None, Role.STAFF, object(), access_token="unit-test-jwt")
        other = CurrentUser("user-other", None, Role.ADMIN, object())
        request = GroceryCrewRequest(product_ids=["SKU1"])
        record = service.schedule(owner, request)
        self.assertEqual(record.status, "queued")
        self.assertIsNone(record.started_at)
        with patch("app.services.workflow_runs.create_user_client", return_value=object()), \
             patch("app.services.workflow_runs.close_user_client"):
            service.execute_in_background(record.workflow_id, owner, request)
        record = service.get(record.workflow_id, owner)
        self.assertEqual(record.status, "succeeded")
        self.assertEqual(record.last_completed_task, "procurement_preparation")
        self.assertIsNotNone(record.finished_at)
        self.assertIsNotNone(record.result.inventory)
        self.assertIsNone(service.get(record.workflow_id, other))
        self.assertEqual(service.get(record.workflow_id, owner).workflow_id, record.workflow_id)

    def test_run_failure_is_sanitized_and_retained(self):
        class FailingOrchestrator:
            def run(self, *_args, **_kwargs):
                raise RuntimeError("provider credential and internal details")

        service = WorkflowRunService(orchestrator=FailingOrchestrator(), store=WorkflowRunStore())
        user = CurrentUser("user-1", None, Role.STAFF, object(), access_token="unit-test-jwt")
        record = service.schedule(user, GroceryCrewRequest(product_ids=["SKU1"]))
        with patch("app.services.workflow_runs.create_user_client", return_value=object()), \
             patch("app.services.workflow_runs.close_user_client"):
            service.execute_in_background(record.workflow_id, user, GroceryCrewRequest(product_ids=["SKU1"]))
        record = service.get(record.workflow_id, user)
        self.assertEqual(record.status, "failed")
        self.assertNotIn("credential", record.error)
        self.assertIsNotNone(record.finished_at)

    def test_status_response_rejects_success_without_all_task_results(self):
        with self.assertRaises(ValueError):
            WorkflowRunView(
                workflow_id=uuid4(), status="succeeded", created_at=datetime.now(timezone.utc),
                started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
                last_completed_task=None, result=None, error=None,
            )


class WorkflowRouteTests(unittest.TestCase):
    def test_authenticated_workflow_routes_are_registered(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/api/v1/agents/replenishment-workflows", paths)
        self.assertIn("post", paths["/api/v1/agents/replenishment-workflows"])
        self.assertIn("/api/v1/agents/replenishment-workflows/{workflow_id}", paths)
        self.assertIn("get", paths["/api/v1/agents/replenishment-workflows/{workflow_id}"])
        self.assertTrue(paths["/api/v1/agents/replenishment-workflows"]["post"].get("security"))
        self.assertTrue(paths["/api/v1/agents/replenishment-workflows/{workflow_id}"]["get"].get("security"))


if __name__ == "__main__":
    unittest.main()
