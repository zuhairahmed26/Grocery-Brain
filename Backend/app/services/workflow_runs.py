"""Owner-scoped bounded process-local workflow status and result storage."""

from datetime import datetime, timezone
from threading import BoundedSemaphore, RLock
from uuid import UUID, uuid4

from app.core.security import CurrentUser
from app.schemas.core import Role
from app.schemas.crew import GroceryCrewRequest, GroceryWorkflowResult, WorkflowRunView
from app.services.crew_orchestrator import CrewOrchestrator, WorkflowBlockedError
from app.services.supabase_client import close_user_client, create_user_client


MAX_RETAINED_WORKFLOWS = 256
MAX_CONCURRENT_WORKFLOWS = 2


class WorkflowCapacityError(RuntimeError):
    """The worker already has the maximum number of active CrewAI runs."""


class WorkflowRunStore:
    """Small in-memory store; each workflow is visible only to its initiating user."""

    def __init__(self, max_records: int = MAX_RETAINED_WORKFLOWS) -> None:
        self._max_records = max_records
        self._lock = RLock()
        self._owners: dict[UUID, str] = {}
        self._records: dict[UUID, WorkflowRunView] = {}

    def create(self, owner_id: str) -> WorkflowRunView:
        now = datetime.now(timezone.utc)
        record = WorkflowRunView(
            workflow_id=uuid4(), status="queued", created_at=now, started_at=None,
            finished_at=None, last_completed_task=None, result=None, error=None,
        )
        with self._lock:
            self._owners[record.workflow_id] = owner_id
            self._records[record.workflow_id] = record
            self._evict_finished()
        return record

    def update(self, workflow_id: UUID, **changes) -> WorkflowRunView:
        with self._lock:
            current = self._records[workflow_id]
            data = current.model_dump(mode="python")
            data.update(changes)
            updated = WorkflowRunView.model_validate(data)
            self._records[workflow_id] = updated
            return updated

    def get(self, workflow_id: UUID, owner_id: str) -> WorkflowRunView | None:
        with self._lock:
            if self._owners.get(workflow_id) != owner_id:
                return None
            return self._records.get(workflow_id)

    def _evict_finished(self) -> None:
        while len(self._records) > self._max_records:
            finished_id = next(
                (key for key, value in self._records.items()
                 if value.status in {"succeeded", "blocked", "failed"}), None
            )
            if finished_id is None:
                break
            self._records.pop(finished_id, None)
            self._owners.pop(finished_id, None)


class WorkflowRunService:
    """Run bounded background jobs with owner-scoped, in-memory status/results."""

    def __init__(self, orchestrator: CrewOrchestrator | None = None,
                 store: WorkflowRunStore | None = None) -> None:
        self.orchestrator = orchestrator or CrewOrchestrator()
        self.store = store or WorkflowRunStore()
        self._slots = BoundedSemaphore(MAX_CONCURRENT_WORKFLOWS)
        self._active_lock = RLock()
        self._active: set[UUID] = set()

    def schedule(self, user: CurrentUser) -> WorkflowRunView:
        if (user.role not in {Role.ADMIN, Role.MANAGER, Role.STAFF}
                or user.db_client is None or not user.access_token):
            raise PermissionError("Authenticated user context is required")
        if not self._slots.acquire(blocking=False):
            raise WorkflowCapacityError("GroceryBrain workflow capacity is currently full")
        try:
            record = self.store.create(user.id)
        except Exception:
            self._slots.release()
            raise
        with self._active_lock:
            self._active.add(record.workflow_id)
        return record

    def execute_in_background(self, workflow_id: UUID, user: CurrentUser,
                              request: GroceryCrewRequest) -> None:
        """Recreate a request-scoped JWT client because FastAPI closes the original on return."""
        with self._active_lock:
            if workflow_id not in self._active:
                return
        worker_client = None
        try:
            if not user.access_token:
                raise RuntimeError("Verified request token is unavailable")
            worker_client = create_user_client(user.access_token)
            worker_user = CurrentUser(
                id=user.id, email=user.email, role=user.role, db_client=worker_client
            )
            self._execute(workflow_id, worker_user, request)
        except Exception:
            current = self.store.get(workflow_id, user.id)
            if current is None:
                return
            self.store.update(
                workflow_id,
                status="failed",
                started_at=current.started_at,
                finished_at=datetime.now(timezone.utc),
                error="Workflow execution failed. Provider and internal details were withheld.",
            )
        finally:
            if worker_client is not None:
                close_user_client(worker_client)
            with self._active_lock:
                self._active.discard(workflow_id)
            self._slots.release()

    def _execute(self, workflow_id: UUID, user: CurrentUser,
                 request: GroceryCrewRequest) -> WorkflowRunView:
        self.store.update(
            workflow_id, status="running", started_at=datetime.now(timezone.utc)
        )

        def progress(task_key: str, result: GroceryWorkflowResult) -> None:
            self.store.update(workflow_id, last_completed_task=task_key, result=result)

        try:
            result = self.orchestrator.run(user, request, progress=progress)
            return self.store.update(
                workflow_id,
                status="succeeded",
                result=result,
                finished_at=datetime.now(timezone.utc),
                error=None,
            )
        except WorkflowBlockedError:
            return self.store.update(
                workflow_id,
                status="blocked",
                finished_at=datetime.now(timezone.utc),
                error="A workflow result failed business validation; downstream work was stopped.",
            )
        except Exception:
            return self.store.update(
                workflow_id,
                status="failed",
                finished_at=datetime.now(timezone.utc),
                error="Workflow execution failed. Provider and internal details were withheld.",
            )

    def get(self, workflow_id: UUID, user: CurrentUser) -> WorkflowRunView | None:
        return self.store.get(workflow_id, user.id)


workflow_run_service = WorkflowRunService()
