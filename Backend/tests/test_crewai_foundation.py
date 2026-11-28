"""Tests for the CrewAI boundary without network calls or database writes."""

import unittest
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from app.agents.registry import AGENT_KEYS, register_agents
from app.core.security import CurrentUser
from app.integrations.crewai_llm import create_crewai_llm
from app.schemas.core import Role
from app.schemas.crew import GroceryCrewRequest, RecommendationDraft
from app.services.crew_orchestrator import CrewOrchestrator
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
                timeout=25,
                max_tokens=4096,
                additional_params={"num_retries": 0},
            )
            llm_type.return_value.call.assert_not_called()

    def test_configured_cohere_adapter_constructs_without_network_call(self):
        llm = create_crewai_llm()
        self.assertEqual(llm.model, "cohere_chat/command-a-plus-05-2026")
        self.assertEqual(llm.timeout, 25)
        self.assertEqual(llm.max_tokens, 4096)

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

    def test_orchestrator_requires_authenticated_database_context(self):
        factory = MagicMock()
        orchestrator = CrewOrchestrator(crew_factory=factory)
        user = CurrentUser("user-1", None, Role.STAFF)
        with self.assertRaisesRegex(PermissionError, "database context"):
            orchestrator.run(user, GroceryCrewRequest(product_ids=["SKU1"]))
        factory.build.assert_not_called()

if __name__ == "__main__":
    unittest.main()
