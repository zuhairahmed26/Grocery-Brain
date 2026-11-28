"""Tests for the CrewAI boundary without network calls or database writes."""

import unittest
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from app.agents.registry import AGENT_KEYS, register_agents
from app.core.security import CurrentUser
from app.integrations.crewai_llm import create_crewai_llm
from app.schemas.core import Role
from app.schemas.crew import GroceryCrewRequest, RecommendationDraft
from app.services.crew_orchestrator import CrewOrchestrationError, CrewOrchestrator
from app.tasks.registry import TaskRegistry, TaskRegistryError, TaskSpec


class CrewFoundationTests(unittest.TestCase):
    def test_cohere_adapter_uses_configured_model_without_calling_provider(self):
        with patch("app.integrations.crewai_llm.settings") as settings, \
             patch("app.integrations.crewai_llm.LLM") as llm_type:
            settings.cohere_api_key.get_secret_value.return_value = "test-only-secret"
            settings.cohere_model = "command-a-plus-05-2026"
            create_crewai_llm()
            llm_type.assert_called_once_with(
                model="cohere_chat/command-a-plus-05-2026",
                api_key="test-only-secret",
                temperature=0,
            )
            llm_type.return_value.call.assert_not_called()

    def test_roster_registers_six_non_delegating_agents(self):
        from crewai import Agent

        with patch("app.agents.registry.Agent", wraps=Agent) as agent_type:
            agents = register_agents("test-llm")
        self.assertEqual(set(agents), AGENT_KEYS)
        self.assertEqual(len(agents), 6)
        self.assertEqual(agent_type.call_count, 6)

    def test_task_registry_rejects_duplicates_and_empty_build(self):
        registry = TaskRegistry()
        with self.assertRaisesRegex(TaskRegistryError, "No GroceryBrain tasks"):
            registry.build({})
        spec = TaskSpec("inspect", "inventory", "Inspect stock", "Stock summary")
        registry.register(spec)
        with self.assertRaisesRegex(TaskRegistryError, "already registered"):
            registry.register(spec)

    def test_structured_contract_requires_pending_human_approval(self):
        valid = RecommendationDraft(product_id="SKU1", recommended_quantity=3, reasoning=["below threshold"])
        self.assertEqual(valid.status, "pending_approval")
        with self.assertRaises(ValidationError):
            RecommendationDraft(product_id="SKU1", recommended_quantity=3,
                                reasoning=["ok"], status="approved")
        with self.assertRaises(ValidationError):
            RecommendationDraft(product_id="SKU1", recommended_quantity=3,
                                reasoning=["ok"], requires_human_approval=False)

    def test_orchestrator_refuses_to_run_without_registered_tasks(self):
        factory = MagicMock()
        orchestrator = CrewOrchestrator(crew_factory=factory)
        user = CurrentUser("user-1", None, Role.STAFF, db_client=object())
        with self.assertRaises(CrewOrchestrationError):
            orchestrator.run(user, GroceryCrewRequest(product_ids=["SKU1"]))
        factory.build.assert_not_called()

    def test_orchestrator_rejects_missing_authenticated_database_context(self):
        orchestrator = CrewOrchestrator()
        user = CurrentUser("user-1", None, Role.STAFF)
        with self.assertRaisesRegex(PermissionError, "database context"):
            orchestrator.run(user, GroceryCrewRequest(product_ids=["SKU1"]))

    def test_orchestration_errors_are_sanitized(self):
        registry = TaskRegistry()
        registry.register(TaskSpec("inspect", "inventory", "Inspect stock", "Stock summary"))
        crew = MagicMock()
        crew.kickoff.side_effect = RuntimeError("secret token and provider details")
        factory = MagicMock()
        factory.build.return_value = crew
        orchestrator = CrewOrchestrator(registry, factory)
        user = CurrentUser("user-1", None, Role.STAFF, db_client=object())
        with self.assertRaises(CrewOrchestrationError) as caught:
            orchestrator.run(user, GroceryCrewRequest(product_ids=["SKU1"]))
        self.assertNotIn("secret token", str(caught.exception))
        factory.build.assert_called_once_with(registry, user)


if __name__ == "__main__":
    unittest.main()
