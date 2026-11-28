"""GroceryBrain CrewAI factory; execution tasks are added in a later stage."""

from typing import Mapping, Sequence

from crewai import Agent, Crew, LLM, Process

from app.agents.registry import AGENT_PROFILES, register_agents
from app.integrations.crewai_llm import create_crewai_llm
from app.core.security import CurrentUser
from app.tools.crewai_registry import build_business_tools
from app.tasks.registry import TaskRegistry


class GroceryCrewFactory:
    """Construct registered agents and a bounded sequential CrewAI crew."""

    def __init__(self, llm_factory=create_crewai_llm) -> None:
        self._llm_factory = llm_factory

    def register_agents(
        self,
        tools_by_agent: Mapping[str, Sequence[object]] | None = None,
    ) -> dict[str, Agent]:
        return register_agents(self._llm_factory(), tools_by_agent)

    def build(
        self,
        task_registry: TaskRegistry,
        user: CurrentUser,
    ) -> Crew:
        # Validate readiness before constructing an LLM adapter or binding tools.
        if not task_registry.specs:
            task_registry.build({})
        tools_by_agent = {
            profile.key: build_business_tools(user, profile.tool_keys)
            for profile in AGENT_PROFILES
        }
        agents = self.register_agents(tools_by_agent)
        tasks = task_registry.build(agents)
        return Crew(
            agents=list(agents.values()),
            tasks=tasks,
            process=Process.sequential,
            verbose=False,
        )
