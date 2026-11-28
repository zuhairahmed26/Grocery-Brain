"""Authenticated endpoints for starting and retrieving GroceryBrain agent workflows."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.core.security import AuthenticatedUser, InventoryUser
from app.schemas.crew import GroceryCrewRequest, WorkflowRunView
from app.services.workflow_runs import WorkflowCapacityError, workflow_run_service


router = APIRouter(prefix="/agents/replenishment-workflows", tags=["agent workflows"])


@router.post("", response_model=WorkflowRunView, status_code=status.HTTP_202_ACCEPTED)
def start_replenishment_workflow(
    payload: GroceryCrewRequest,
    background_tasks: BackgroundTasks,
    user: InventoryUser,
) -> WorkflowRunView:
    """Queue a bounded workflow and return a pollable owner-scoped run id."""
    try:
        record = workflow_run_service.schedule(user, payload)
        background_tasks.add_task(
            workflow_run_service.execute_in_background, record.workflow_id, user, payload
        )
        return record
    except WorkflowCapacityError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None


@router.get("/{workflow_id}", response_model=WorkflowRunView)
def get_replenishment_workflow(workflow_id: UUID, user: AuthenticatedUser) -> WorkflowRunView:
    """Return status/results only to the authenticated user who started the run."""
    record = workflow_run_service.get(workflow_id, user)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found")
    return record
