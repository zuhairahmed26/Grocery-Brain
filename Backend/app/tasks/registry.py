"""Explicit task registration; Stage 1 intentionally ships with no executable tasks."""

from dataclasses import dataclass
from typing import Type

from crewai import Agent, Task
from pydantic import BaseModel

from app.agents.registry import AGENT_KEYS


class TaskRegistryError(ValueError):
    """Raised for missing, duplicate, or invalid CrewAI task definitions."""


@dataclass(frozen=True)
class TaskSpec:
    key: str
    agent_key: str
    description: str
    expected_output: str
    output_model: Type[BaseModel] | None = None
    context_keys: tuple[str, ...] = ()


class TaskRegistry:
    """Collect task specs and materialize CrewAI tasks against registered agents."""

    def __init__(self) -> None:
        self._specs: dict[str, TaskSpec] = {}

    @property
    def specs(self) -> tuple[TaskSpec, ...]:
        return tuple(self._specs.values())

    def register(self, spec: TaskSpec) -> None:
        if spec.key in self._specs:
            raise TaskRegistryError(f"Task key is already registered: {spec.key}")
        if spec.agent_key not in AGENT_KEYS:
            raise TaskRegistryError(f"Task references unknown agent key: {spec.agent_key}")
        if not spec.description.strip() or not spec.expected_output.strip():
            raise TaskRegistryError("Task description and expected output are required")
        if spec.key in spec.context_keys:
            raise TaskRegistryError("A task cannot depend on itself")
        self._specs[spec.key] = spec

    def build(self, agents: dict[str, Agent]) -> list[Task]:
        if not self._specs:
            raise TaskRegistryError("No GroceryBrain tasks are registered; the workflow is not ready to run")
        missing_agents = {spec.agent_key for spec in self._specs.values()} - set(agents)
        if missing_agents:
            raise TaskRegistryError(f"Task agents are not registered: {sorted(missing_agents)}")

        tasks = []
        built_by_key: dict[str, Task] = {}
        for spec in self._specs.values():
            missing_context = set(spec.context_keys) - set(built_by_key)
            if missing_context:
                raise TaskRegistryError(
                    f"Task dependencies must be registered earlier: {sorted(missing_context)}"
                )
            options = {"output_pydantic": spec.output_model} if spec.output_model else {}
            task = Task(
                description=spec.description,
                expected_output=spec.expected_output,
                agent=agents[spec.agent_key],
                context=[built_by_key[key] for key in spec.context_keys],
                **options,
            )
            tasks.append(task)
            built_by_key[spec.key] = task
        return tasks
