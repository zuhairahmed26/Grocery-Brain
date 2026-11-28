"""Stage 2 task contracts and tool security, with no external writes/calls."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from app.core.security import CurrentUser
from app.schemas.core import Role
from app.schemas.crew import (
    DecisionTaskOutput,
    ForecastingTaskOutput,
    InventoryTaskOutput,
    ProcurementPreparation,
    ProcurementTaskOutput,
    ProductForecastResult,
    ProposalValidationResult,
    ReplenishmentProposal,
    SalesAnalysisTaskOutput,
    ValidationTaskOutput,
)
from app.services.crew_orchestrator import CrewExecutionDisabled, CrewOrchestrator
from app.tasks.grocery_workflow import WORKFLOW_TASK_SPECS, create_grocery_task_registry
from app.tasks.registry import TaskRegistry, TaskRegistryError, TaskSpec
from app.tools.crewai_registry import (
    BUSINESS_TOOL_DEFINITIONS,
    BoundBusinessTool,
    SalesAnalysisArgs,
    build_business_tools,
)


class WorkflowRegistrationTests(unittest.TestCase):
    def test_registers_six_tasks_in_required_agent_order(self):
        registry = create_grocery_task_registry()
        expected = ["inventory", "sales_analysis", "forecasting", "decision", "validation", "procurement"]
        self.assertEqual(len(registry.specs), 6)
        self.assertEqual([spec.agent_key for spec in registry.specs], expected)
        self.assertEqual([spec.key for spec in registry.specs], [
            "inventory_review", "sales_review", "demand_forecast", "replenishment_decision",
            "recommendation_validation", "procurement_preparation",
        ])

    def test_tasks_are_bound_to_correct_agents_and_only_declared_context(self):
        registry = create_grocery_task_registry()
        agents = {key: object() for key in {spec.agent_key for spec in registry.specs}}
        made = []

        def fake_task(**kwargs):
            task = SimpleNamespace(**kwargs)
            made.append(task)
            return task

        with patch("app.tasks.registry.Task", side_effect=fake_task):
            tasks = registry.build(agents)
        self.assertEqual(len(tasks), 6)
        self.assertEqual([task.agent for task in tasks], [agents[s.agent_key] for s in registry.specs])
        self.assertEqual([task.output_pydantic for task in tasks], [s.output_model for s in registry.specs])
        by_key = {spec.key: index for index, spec in enumerate(registry.specs)}
        for index, spec in enumerate(registry.specs):
            self.assertEqual(tasks[index].context, [tasks[by_key[k]] for k in spec.context_keys])

    def test_crewai_materializes_all_six_real_task_objects_without_running_them(self):
        from crewai import LLM, Task
        from app.agents.registry import register_agents

        # Constructing the LLM/agents/tasks is local configuration only; no kickoff occurs.
        agents = register_agents(LLM(model="openai/gpt-4o-mini", api_key="test-only-unused"))
        tasks = create_grocery_task_registry().build(agents)
        self.assertEqual(len(tasks), 6)
        self.assertTrue(all(isinstance(task, Task) for task in tasks))
        self.assertTrue(all(task.output_pydantic is spec.output_model
                            for task, spec in zip(tasks, WORKFLOW_TASK_SPECS)))

    def test_rejects_forward_or_unregistered_context_dependencies(self):
        registry = TaskRegistry()
        registry.register(TaskSpec("later", "sales_analysis", "Sales", "Summary", context_keys=("earlier",)))
        registry.register(TaskSpec("earlier", "inventory", "Stock", "Summary"))
        with self.assertRaisesRegex(TaskRegistryError, "registered earlier"):
            registry.build({"sales_analysis": object(), "inventory": object()})

    def test_orchestrator_keeps_llm_execution_disabled(self):
        factory = MagicMock()
        orchestrator = CrewOrchestrator(crew_factory=factory)
        with self.assertRaises(CrewExecutionDisabled):
            orchestrator.run(CurrentUser("u1", None, Role.STAFF, object()), MagicMock())
        factory.build.assert_not_called()


class Stage2OutputSchemaTests(unittest.TestCase):
    def test_explicit_empty_inventory_and_sales_are_valid(self):
        self.assertEqual(InventoryTaskOutput(
            data_available=False, products=[], unavailable_product_ids=[], validation_notes=["No products found"]
        ).products, [])
        self.assertEqual(SalesAnalysisTaskOutput(
            data_available=False, products=[], data_quality_observations=["No dated sales found"]
        ).products, [])
        with self.assertRaises(ValidationError):
            InventoryTaskOutput(data_available=True, products=[], unavailable_product_ids=[], validation_notes=[])
        with self.assertRaises(ValidationError):
            SalesAnalysisTaskOutput(data_available=True, products=[], data_quality_observations=[])

    def test_forecast_schema_does_not_allow_unsupported_or_incomplete_metrics(self):
        unavailable = ProductForecastResult(
            product_id="SKU1", forecast_available=False,
            limitation="Phase 3 baseline does not define a production forecast horizon.",
        )
        self.assertIsNone(unavailable.predicted_demand)
        with self.assertRaises(ValidationError):
            ProductForecastResult(product_id="SKU1", forecast_available=True, predicted_demand=4)
        with self.assertRaises(ValidationError):
            ProductForecastResult(product_id="SKU1", forecast_available=False, predicted_demand=4,
                                  limitation="Unavailable")
        self.assertEqual(ForecastingTaskOutput(products=[unavailable], methodology="Phase 3 baseline").methodology,
                         "Phase 3 baseline")

    def test_decision_validation_and_procurement_contracts_enforce_approval_boundary(self):
        proposal = ReplenishmentProposal(
            proposal_id="SKU1", product_id="SKU1", current_stock=2, reorder_level=5, predicted_demand=None,
            recommended_quantity=3, reasoning=["Below reorder threshold"],
        )
        DecisionTaskOutput(proposals=[proposal], no_replenishment_product_ids=[])
        with self.assertRaises(ValidationError):
            ReplenishmentProposal(proposal_id="SKU1", product_id="SKU1", current_stock=2, reorder_level=5,
                                  recommended_quantity=-1, reasoning=["bad"])
        with self.assertRaises(ValidationError):
            ReplenishmentProposal(proposal_id="SKU1", product_id="SKU1", current_stock=2, reorder_level=5,
                                  recommended_quantity=3, reasoning=["bad"], status="approved")
        with self.assertRaises(ValidationError):
            ProposalValidationResult(proposal_id="SKU1", product_id="SKU1", valid=False)
        ValidationTaskOutput(results=[ProposalValidationResult(
            proposal_id="SKU1", product_id="SKU1", valid=True, findings=[], required_corrections=[]
        )])
        ProcurementTaskOutput(preparations=[ProcurementPreparation(
            proposal_id="SKU1", product_id="SKU1", recommended_quantity=3,
            preparation_notes=["Ready for manager review"]
        )], awaiting_human_approval=True)
        with self.assertRaises(ValidationError):
            ProcurementPreparation(proposal_id="SKU1", product_id="SKU1", validated=False, recommended_quantity=3,
                                   preparation_notes=["invalid"])
        with self.assertRaises(ValidationError):
            ProcurementPreparation(proposal_id="SKU1", product_id="SKU1", recommended_quantity=3,
                                   execution_eligible=True, preparation_notes=["invalid"])

    def test_incomplete_outputs_and_mismatched_proposal_references_are_rejected(self):
        with self.assertRaises(ValidationError):
            InventoryTaskOutput(data_available=False, products=[])
        with self.assertRaises(ValidationError):
            DecisionTaskOutput(proposals=[])
        with self.assertRaises(ValidationError):
            ReplenishmentProposal(proposal_id="proposal-2", product_id="SKU1", current_stock=0,
                                  reorder_level=1, recommended_quantity=1, reasoning=["reason"])
        with self.assertRaises(ValidationError):
            DecisionTaskOutput(proposals=[
                ReplenishmentProposal(proposal_id="SKU1", product_id="SKU1", current_stock=0,
                                      reorder_level=1, recommended_quantity=1, reasoning=["reason"]),
                ReplenishmentProposal(proposal_id="SKU1", product_id="SKU1", current_stock=0,
                                      reorder_level=1, recommended_quantity=2, reasoning=["reason"]),
            ], no_replenishment_product_ids=[])


class ToolSecurityTests(unittest.TestCase):
    def test_every_registered_tool_declares_an_explicit_role_allowlist(self):
        self.assertTrue(BUSINESS_TOOL_DEFINITIONS)
        for definition in BUSINESS_TOOL_DEFINITIONS.values():
            self.assertIsInstance(definition.allowed_roles, frozenset)
            self.assertTrue(definition.allowed_roles)
        self.assertNotIn("purchase_order_execution", BUSINESS_TOOL_DEFINITIONS)
        self.assertNotIn("approve_purchase_order", BUSINESS_TOOL_DEFINITIONS)
        self.assertNotIn("reject_purchase_order", BUSINESS_TOOL_DEFINITIONS)

    def test_staff_cannot_register_or_construct_purchase_order_creation_tool(self):
        staff = CurrentUser("staff-1", None, Role.STAFF, object())
        self.assertNotIn("purchase_order_creation", {
            tool.name for tool in build_business_tools(staff, ["purchase_order_creation"])
        })
        with self.assertRaises(PermissionError):
            BoundBusinessTool(user=staff, definition=BUSINESS_TOOL_DEFINITIONS["purchase_order_creation"])
        for role in (Role.ADMIN, Role.MANAGER):
            user = CurrentUser(f"{role.value}-1", None, role, object())
            tool = build_business_tools(user, ["purchase_order_creation"])
            self.assertEqual([item.name for item in tool], ["purchase_order_creation"])

    def test_procurement_agent_has_no_database_tools(self):
        from app.agents.registry import AGENT_PROFILES

        procurement = next(profile for profile in AGENT_PROFILES if profile.key == "procurement")
        self.assertEqual(procurement.tool_keys, ())
        restricted = {"purchase_order_creation", "approve_purchase_order", "reject_purchase_order",
                      "purchase_order_execution"}
        self.assertTrue(all(not (set(profile.tool_keys) & restricted) for profile in AGENT_PROFILES))

    def test_tool_is_bound_to_authenticated_user_and_rejects_identity_override(self):
        user = CurrentUser("authenticated-user", None, Role.STAFF, object())
        definition = BUSINESS_TOOL_DEFINITIONS["product_lookup"]
        handler = MagicMock(return_value={"product_id": "SKU1"})
        # Frozen definition: replace only the handler, retaining its allowlist.
        from dataclasses import replace
        tool = BoundBusinessTool(user=user, definition=replace(definition, handler=handler))
        result = tool._run(product_id="SKU1")
        self.assertIn("SKU1", result)
        handler.assert_called_once_with(user, product_id="SKU1")
        with self.assertRaises(ValidationError):
            tool.args_schema.model_validate({"product_id": "SKU1", "user_id": "attacker-choice"})
        self.assertNotIn("db_client", str(tool.args_schema.model_fields))

    def test_tool_failures_do_not_expose_internal_details(self):
        user = CurrentUser("u1", None, Role.STAFF, object())
        definition = BUSINESS_TOOL_DEFINITIONS["product_lookup"]
        from dataclasses import replace
        tool = BoundBusinessTool(
            user=user,
            definition=replace(definition, handler=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                RuntimeError("secret internal detail")
            )),
        )
        with self.assertRaisesRegex(RuntimeError, "input or data may be unavailable") as caught:
            tool._run(product_id="SKU1")
        self.assertNotIn("secret internal detail", str(caught.exception))

    def test_two_user_wrappers_keep_distinct_identity_and_database_contexts(self):
        from dataclasses import replace

        definition = BUSINESS_TOOL_DEFINITIONS["inventory_check"]
        handler = MagicMock(side_effect=lambda user, product_id: {
            "user": user.id, "db": user.db_client, "product_id": product_id
        })
        first = CurrentUser("user-a", None, Role.STAFF, object())
        second = CurrentUser("user-b", None, Role.STAFF, object())
        first_tool = BoundBusinessTool(user=first, definition=replace(definition, handler=handler))
        second_tool = BoundBusinessTool(user=second, definition=replace(definition, handler=handler))
        first_tool._run(product_id="SKU1")
        second_tool._run(product_id="SKU1")
        self.assertEqual(handler.call_args_list[0].args[0], first)
        self.assertEqual(handler.call_args_list[1].args[0], second)
        self.assertIsNot(first.db_client, second.db_client)

    def test_tools_require_an_authenticated_request_client(self):
        with self.assertRaisesRegex(PermissionError, "database context"):
            build_business_tools(CurrentUser("u1", None, Role.STAFF), ["product_lookup"])

    def test_sales_tool_date_range_is_validated(self):
        with self.assertRaises(ValidationError):
            SalesAnalysisArgs.model_validate({
                "product_id": "SKU1", "start": "2026-11-29", "end": "2026-11-01"
            })


if __name__ == "__main__":
    unittest.main()
