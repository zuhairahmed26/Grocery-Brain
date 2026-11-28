"""Authenticated, bounded entry point for future GroceryBrain CrewAI workflows."""

from typing import Any

from app.core.security import CurrentUser
from app.schemas.crew import GroceryCrewOutput, GroceryCrewRequest
from app.schemas.core import Role
from app.tasks.registry import TaskRegistry
from app.crews.grocery_crew import GroceryCrewFactory


class CrewOrchestrationError(RuntimeError):
    """Safe workflow error with no upstream credential or request detail."""


class CrewOrchestrator:
    """Prepare/run explicitly registered tasks under a user's request-scoped context."""

    def __init__(self, task_registry: TaskRegistry | None = None,
                 crew_factory: GroceryCrewFactory | None = None) -> None:
        self.task_registry = task_registry or TaskRegistry()
        self.crew_factory = crew_factory or GroceryCrewFactory()

    def run(self, user: CurrentUser, request: GroceryCrewRequest) -> GroceryCrewOutput:
        if user.role not in {Role.ADMIN, Role.MANAGER, Role.STAFF}:
            raise PermissionError("Authenticated GroceryBrain role required")
        if user.db_client is None:
            raise PermissionError("Authenticated user database context required")
        if not self.task_registry.specs:
            raise CrewOrchestrationError("GroceryBrain workflow is not configured")
        try:
            crew = self.crew_factory.build(self.task_registry, user)
            result: Any = crew.kickoff(inputs=request.model_dump(mode="json"))
            if isinstance(result, GroceryCrewOutput):
                return result
            if hasattr(result, "pydantic") and isinstance(result.pydantic, GroceryCrewOutput):
                return result.pydantic
            if hasattr(result, "json_dict") and result.json_dict:
                return GroceryCrewOutput.model_validate(result.json_dict)
            return GroceryCrewOutput.model_validate_json(str(result))
        except PermissionError:
            raise
        except Exception as exc:
            raise CrewOrchestrationError("GroceryBrain workflow failed or is not configured") from exc
