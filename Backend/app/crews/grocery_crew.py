"""GroceryBrain CrewAI factory; execution tasks are added in a later stage."""

from time import monotonic
from typing import Callable, Mapping, Sequence

from crewai import Agent, Crew, LLM, Process

from app.agents.registry import AGENT_PROFILES, register_agents
from app.integrations.crewai_llm import create_crewai_llm
from app.core.security import CurrentUser
from app.tools.crewai_registry import build_business_tools
from app.tasks.registry import TaskRegistry, TaskSpec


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
        task_output_callback: Callable[[str, object], None] | None = None,
        deadline: float | None = None,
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
        if task_output_callback is not None:
            for task, spec in zip(tasks, task_registry.specs):
                task.callback = self._validated_callback(spec, task_output_callback, deadline)
        return Crew(
            agents=list(agents.values()),
            tasks=tasks,
            process=Process.sequential,
            max_rpm=10,
            verbose=False,
        )

    @staticmethod
    def _validated_callback(spec: TaskSpec, callback, deadline: float | None):
        def validate_and_continue(task_output) -> None:
            if deadline is not None and monotonic() > deadline:
                raise TimeoutError("GroceryBrain workflow deadline exceeded")
            if spec.output_model is None:
                raise ValueError("Every executable GroceryBrain task requires an output model")
            if task_output.pydantic is not None:
                parsed = spec.output_model.model_validate(task_output.pydantic)
            else:
                parsed = spec.output_model.model_validate_json(task_output.raw)
            callback(spec.key, parsed)
            if deadline is not None and monotonic() > deadline:
                raise TimeoutError("GroceryBrain workflow deadline exceeded")

        return validate_and_continue
