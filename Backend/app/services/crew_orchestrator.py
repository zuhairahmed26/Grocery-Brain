"""Authenticated, bounded entry point for future GroceryBrain CrewAI workflows."""

from app.core.security import CurrentUser
from app.schemas.crew import GroceryCrewRequest
from app.schemas.core import Role
from app.tasks.registry import TaskRegistry
from app.tasks.grocery_workflow import create_grocery_task_registry
from app.crews.grocery_crew import GroceryCrewFactory


class CrewOrchestrationError(RuntimeError):
    """Safe workflow error with no upstream credential or request detail."""


class CrewExecutionDisabled(CrewOrchestrationError):
    """LLM-driven execution remains disabled until a later implementation stage."""


class CrewOrchestrator:
    """Prepare/run explicitly registered tasks under a user's request-scoped context."""

    def __init__(self, task_registry: TaskRegistry | None = None,
                 crew_factory: GroceryCrewFactory | None = None) -> None:
        self.task_registry = task_registry if task_registry is not None else create_grocery_task_registry()
        self.crew_factory = crew_factory or GroceryCrewFactory()

    def run(self, user: CurrentUser, request: GroceryCrewRequest) -> None:
        if user.role not in {Role.ADMIN, Role.MANAGER, Role.STAFF}:
            raise PermissionError("Authenticated GroceryBrain role required")
        if user.db_client is None:
            raise PermissionError("Authenticated user database context required")
        # Stage 2 defines and tests tasks only. No API or service caller may run a
        # paid LLM workflow until the subsequent stage explicitly enables it.
        raise CrewExecutionDisabled("GroceryBrain agent execution is disabled in this implementation stage")
