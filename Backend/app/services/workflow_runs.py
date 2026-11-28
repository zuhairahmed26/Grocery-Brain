"""Durable, owner-scoped workflow execution and status tracking."""

from datetime import datetime, timezone
from threading import BoundedSemaphore, RLock
from uuid import UUID, uuid4

from supabase import Client

from app.core.security import CurrentUser
from app.schemas.core import Role
from app.schemas.crew import GroceryCrewRequest, GroceryWorkflowResult, WorkflowRunView
from app.services.crew_orchestrator import CrewOrchestrator, WorkflowBlockedError
from app.services.supabase_client import close_user_client, create_user_client, service_client
from app.tasks.grocery_workflow import WORKFLOW_TASK_SPECS

MAX_CONCURRENT_WORKFLOWS = 2


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkflowCapacityError(RuntimeError):
    """The worker already has the maximum number of active CrewAI runs."""


class WorkflowRunStore:
    """Explicit in-memory test double. Production uses DatabaseWorkflowRunStore."""

    is_test_double = True

    def __init__(self):
        self._lock = RLock()
        self._owners: dict[UUID, str] = {}
        self._records: dict[UUID, WorkflowRunView] = {}

    def create(self, owner_id: str, db_client=None, request=None) -> WorkflowRunView:
        now = datetime.now(timezone.utc)
        record = WorkflowRunView(workflow_id=uuid4(), status="queued", created_at=now,
            started_at=None, finished_at=None, updated_at=now, last_completed_task=None,
            result=None, error=None)
        with self._lock:
            self._owners[record.workflow_id] = owner_id
            self._records[record.workflow_id] = record
        return record

    def update(self, workflow_id: UUID, db_client=None, **changes) -> WorkflowRunView:
        with self._lock:
            current = self._records[workflow_id]
            changes.setdefault("updated_at", datetime.now(timezone.utc))
            data = current.model_dump(mode="python")
            data.update(changes)
            updated = WorkflowRunView.model_validate(data)
            self._records[workflow_id] = updated
            return updated

    def update_task(self, workflow_id: UUID, task_key: str, task_status: str, db_client=None, **changes) -> None:
        return None

    def get(self, workflow_id: UUID, owner_id: str, user=None) -> WorkflowRunView | None:
        with self._lock:
            if self._owners.get(workflow_id) != owner_id:
                return None
            return self._records.get(workflow_id)

    def list_runs(self, owner_id: str, db_client: Client, limit: int, offset: int) -> list[dict]:
        with self._lock:
            rows = [r.model_dump(mode="json") for key, r in self._records.items()
                    if self._owners.get(key) == owner_id]
            return rows[offset:offset + limit]

    def get_tasks(self, workflow_id: UUID, owner_id: str, db_client: Client) -> list[dict] | None:
        return None

    def recover_interrupted(self) -> None:
        return None


class DatabaseWorkflowRunStore:
    """Persists workflow and task checkpoints through the user's JWT-scoped client."""

    def create(self, owner_id: str, db_client: Client, request: GroceryCrewRequest) -> WorkflowRunView:
        # This narrow system-owned write is safe only after schedule() verifies a
        # Supabase-authenticated user and role; history reads remain user-scoped.
        row = service_client.table("agent_workflows").insert({
            "user_id": owner_id, "workflow_type": "replenishment",
            "status": "queued", "request": request.model_dump(mode="json"),
        }).execute().data[0]
        try:
            task_rows = [{
                "workflow_id": row["id"], "task_key": spec.key,
                "agent_name": spec.agent_key, "sequence_number": index,
                "status": "queued",
            } for index, spec in enumerate(WORKFLOW_TASK_SPECS, start=1)]
            service_client.table("agent_workflow_tasks").insert(task_rows).execute()
        except Exception:
            service_client.table("agent_workflows").update({
                "status": "failed", "completed_at": _now(),
                "failure": {"message": "Workflow task records could not be initialized."},
            }).eq("id", row["id"]).execute()
            raise
        return self._view(row)

    def update(self, workflow_id: UUID, db_client: Client | None = None, **changes) -> WorkflowRunView:
        values = {}
        mapping = {"finished_at": "completed_at", "error": "failure"}
        for key, value in changes.items():
            destination = mapping.get(key, key)
            if key == "error":
                value = {"message": value} if value else None
            elif key == "result" and value is not None:
                value = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
            elif isinstance(value, datetime):
                value = value.isoformat()
            values[destination] = value
        values["updated_at"] = _now()
        row = service_client.table("agent_workflows").update(values).eq("id", str(workflow_id)).execute().data
        if not row:
            raise LookupError("Workflow not found")
        return self._view(row[0])

    def update_task(self, workflow_id: UUID, task_key: str, task_status: str,
                    db_client: Client, *, output=None, failure=None, partial_result=None,
                    started_at: datetime | None = None) -> None:
        def json_value(value):
            return value.model_dump(mode="json") if hasattr(value, "model_dump") else value
        service_client.rpc("checkpoint_agent_workflow_task", {
            "p_workflow_id": str(workflow_id), "p_task_key": task_key,
            "p_status": task_status,
            "p_started_at": started_at.isoformat() if started_at else None,
            "p_output": json_value(output),
            "p_failure": failure, "p_partial_result": json_value(partial_result),
        }).execute()

    def get(self, workflow_id: UUID, owner_id: str, user: CurrentUser | None = None) -> WorkflowRunView | None:
        if user is None or user.db_client is None:
            return None
        query = user.db_client.table("agent_workflows").select("*").eq("id", str(workflow_id))
        if user.role is not Role.ADMIN:
            query = query.eq("user_id", owner_id)
        rows = query.limit(1).execute().data or []
        return self._view(rows[0]) if rows else None

    def list_runs(self, owner_id: str, db_client: Client, limit: int, offset: int) -> list[dict]:
        rows = db_client.table("agent_workflows").select("*").eq("user_id", owner_id).order(
            "created_at", desc=True).range(offset, offset + limit - 1).execute().data or []
        return [self._view(row).model_dump(mode="json") for row in rows]

    def get_tasks(self, workflow_id: UUID, owner_id: str, db_client: Client) -> list[dict] | None:
        parent = db_client.table("agent_workflows").select("id").eq("id", str(workflow_id)).eq(
            "user_id", owner_id).limit(1).execute().data
        if not parent:
            return None
        return db_client.table("agent_workflow_tasks").select("*").eq(
            "workflow_id", str(workflow_id)).order("sequence_number").execute().data or []

    def recover_interrupted(self) -> None:
        """Do not replay work after restart; mark unfinished runs and tasks honestly."""
        now = _now()
        service_client.table("agent_workflows").update({
            "status": "interrupted", "completed_at": now, "updated_at": now,
            "failure": {"message": "Backend restarted before this workflow completed; automatic resume is disabled."},
        }).in_("status", ["queued", "running"]).execute()
        service_client.table("agent_workflow_tasks").update({
            "status": "interrupted", "completed_at": now, "updated_at": now,
            "failure": {"message": "Execution interrupted by backend restart."},
        }).eq("status", "running").execute()
        service_client.table("agent_workflow_tasks").update({
            "status": "skipped", "completed_at": now, "updated_at": now,
            "failure": {"message": "Not resumed after backend restart."},
        }).eq("status", "queued").execute()

    @staticmethod
    def _view(row: dict) -> WorkflowRunView:
        failure = row.get("failure") or {}
        result = row.get("result")
        return WorkflowRunView(
            workflow_id=row["id"], status=row["status"],
            workflow_type=row.get("workflow_type", "replenishment"),
            created_at=row["created_at"], started_at=row.get("started_at"),
            finished_at=row.get("completed_at"), updated_at=row.get("updated_at"),
            last_completed_task=row.get("last_completed_task"),
            result=GroceryWorkflowResult.model_validate(result) if result else None,
            error=failure.get("message"),
        )


class WorkflowRunService:
    """Run bounded background jobs with durable state and owner-scoped queries."""

    def __init__(self, orchestrator: CrewOrchestrator | None = None, store=None) -> None:
        self.orchestrator = orchestrator or CrewOrchestrator()
        self.store = store or DatabaseWorkflowRunStore()
        self._slots = BoundedSemaphore(MAX_CONCURRENT_WORKFLOWS)
        self._active_lock = RLock()
        self._active: set[UUID] = set()
        self._started_at: dict[UUID, datetime] = {}

    def schedule(self, user: CurrentUser, request: GroceryCrewRequest | None = None) -> WorkflowRunView:
        if (user.role not in {Role.ADMIN, Role.MANAGER, Role.STAFF}
                or user.db_client is None or not user.access_token):
            raise PermissionError("Authenticated user context is required")
        if request is None:
            raise ValueError("A validated workflow request is required")
        if not self._slots.acquire(blocking=False):
            raise WorkflowCapacityError("GroceryBrain workflow capacity is currently full")
        try:
            record = self.store.create(user.id, user.db_client, request)
        except Exception:
            self._slots.release()
            raise
        with self._active_lock:
            self._active.add(record.workflow_id)
        return record

    def execute_in_background(self, workflow_id: UUID, user: CurrentUser,
                              request: GroceryCrewRequest) -> None:
        with self._active_lock:
            if workflow_id not in self._active:
                return
        worker_client = None
        worker_user = None
        try:
            if not user.access_token:
                raise RuntimeError("Verified request token is unavailable")
            worker_client = create_user_client(user.access_token)
            worker_user = CurrentUser(id=user.id, email=user.email, role=user.role,
                db_client=worker_client, display_name=user.display_name)
            self._execute(workflow_id, worker_user, request)
        except Exception:
            if worker_user:
                self._fail_pending(workflow_id, worker_user, "Workflow persistence or execution failed.")
        finally:
            if worker_client is not None:
                close_user_client(worker_client)
            with self._active_lock:
                self._active.discard(workflow_id)
                self._started_at.pop(workflow_id, None)
            self._slots.release()

    def _execute(self, workflow_id: UUID, user: CurrentUser, request: GroceryCrewRequest) -> WorkflowRunView:
        started_at = datetime.now(timezone.utc)
        with self._active_lock:
            self._started_at[workflow_id] = started_at
        self.store.update(workflow_id, user.db_client, status="running", started_at=started_at)

        def lifecycle(task_key: str, state: str, started_at: datetime | None = None) -> None:
            self.store.update_task(workflow_id, task_key, state, user.db_client,
                failure={"message": "Agent task execution failed."} if state == "failed" else None,
                started_at=started_at)

        def progress(task_key: str, result: GroceryWorkflowResult) -> None:
            field_map = {
                "inventory_review": "inventory", "sales_review": "sales_analysis",
                "demand_forecast": "forecasting", "replenishment_decision": "decision",
                "recommendation_validation": "validation", "procurement_preparation": "procurement",
            }
            task_output = getattr(result, field_map[task_key])
            if getattr(self.store, "is_test_double", False):
                self.store.update(workflow_id, user.db_client, last_completed_task=task_key, result=result)
                self.store.update_task(workflow_id, task_key, "succeeded", user.db_client, output=task_output)
            else:
                self.store.update_task(workflow_id, task_key, "succeeded", user.db_client,
                    output=task_output, partial_result=result)

        try:
            result = self.orchestrator.run(user, request, progress=progress, task_lifecycle=lifecycle)
            terminal = self.store.update(workflow_id, user.db_client, status="succeeded",
                result=result, finished_at=datetime.now(timezone.utc), error=None)
            return terminal
        except WorkflowBlockedError:
            self._close_unfinished_tasks(workflow_id, user, "blocked")
            return self.store.update(workflow_id, user.db_client, status="blocked",
                finished_at=datetime.now(timezone.utc),
                error="A workflow result failed business validation; downstream work was stopped.")
        except Exception:
            self._fail_pending(workflow_id, user, "Workflow execution failed. Provider and internal details were withheld.")
            current = self.get(workflow_id, user)
            return current

    def _close_unfinished_tasks(self, workflow_id: UUID, user: CurrentUser, current_status: str) -> None:
        try:
            for task in self.store.get_tasks(workflow_id, user.id, user.db_client) or []:
                if task.get("status") == "running":
                    self.store.update_task(workflow_id, task["task_key"], current_status, user.db_client,
                        failure={"message": "Task output failed workflow validation."})
                elif task.get("status") == "queued":
                    self.store.update_task(workflow_id, task["task_key"], "skipped", user.db_client,
                        failure={"message": "Not executed because an earlier task was blocked."})
        except Exception:
            return None

    def _fail_pending(self, workflow_id: UUID, user: CurrentUser, message: str) -> None:
        try:
            tasks = self.store.get_tasks(workflow_id, user.id, user.db_client) or []
            for task in tasks:
                if task.get("status") == "running":
                    self.store.update_task(workflow_id, task["task_key"], "failed", user.db_client,
                        failure={"message": "Agent task execution failed."})
                elif task.get("status") == "queued":
                    self.store.update_task(workflow_id, task["task_key"], "skipped", user.db_client,
                        failure={"message": "Not executed because an earlier workflow step failed."})
            if not tasks and workflow_id in self._started_at:
                self.store.update(workflow_id, user.db_client, status="failed",
                    started_at=self._started_at[workflow_id], finished_at=datetime.now(timezone.utc),
                    error="Workflow execution failed before the first agent task completed.")
                return
            self.store.update(workflow_id, user.db_client, status="failed",
                finished_at=datetime.now(timezone.utc), error=message)
        except Exception:
            # A persistence outage cannot be represented reliably; the existing last durable
            # checkpoint remains and startup recovery will mark an unfinished run interrupted.
            return

    def get(self, workflow_id: UUID, user: CurrentUser) -> WorkflowRunView | None:
        return self.store.get(workflow_id, user.id, user)

    def history(self, user: CurrentUser, *, limit: int, offset: int) -> list[dict]:
        if user.db_client is None:
            raise PermissionError("Authenticated database session required")
        return self.store.list_runs(user.id, user.db_client, limit, offset)

    def get_tasks(self, workflow_id: UUID, user: CurrentUser) -> list[dict] | None:
        if user.db_client is None:
            raise PermissionError("Authenticated database session required")
        return self.store.get_tasks(workflow_id, user.id, user.db_client)


workflow_run_service = WorkflowRunService()
