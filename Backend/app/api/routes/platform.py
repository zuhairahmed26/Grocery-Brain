"""Database-backed dashboard, analytics, audit, notification and settings APIs."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.core.security import AuthenticatedUser, CurrentUser, InventoryUser, ManagerUser
from app.repositories.grocery import GroceryRepository
from app.schemas.platform import (AuditEvent, DashboardMetrics, Notification, SalesAnalytics,
                                  SalesTransactionPage, StoreSettings, StoreSettingsView,
                                  WorkflowHistoryPage, WorkflowTaskRecord)
from app.services.workflow_runs import workflow_run_service

router = APIRouter()


def repository(user: CurrentUser) -> GroceryRepository:
    if user.db_client is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authenticated database session required")
    return GroceryRepository(user.db_client)


def _range(start: date | None, end: date | None) -> tuple[datetime | None, datetime | None]:
    if start and end and start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "start must be on or before end")
    start_at = datetime.combine(start, time.min, timezone.utc) if start else None
    end_at = datetime.combine(end + timedelta(days=1), time.min, timezone.utc) - timedelta(microseconds=1) if end else None
    return start_at, end_at


@router.get("/dashboard/metrics", response_model=DashboardMetrics, tags=["dashboard"])
def dashboard_metrics(user: InventoryUser, expiry_days: Annotated[int | None, Query(ge=0, le=3650)] = None,
                      start: date | None = None, end: date | None = None):
    """Return live aggregates; threshold-based metrics are null until configured."""
    try:
        start_at, end_at = _range(start, end)
        return repository(user).dashboard_metrics(expiry_days, start_at, end_at)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Dashboard query failed") from None


@router.get("/sales/transactions", response_model=SalesTransactionPage, tags=["sales analytics"])
def sales_transactions(
    user: InventoryUser, start: date | None = None, end: date | None = None,
    product_id: str | None = None, category_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Read actual transaction lines and aggregates; this endpoint never writes sales."""
    start_at, end_at = _range(start, end)
    try:
        items = repository(user).sales_transactions(
            start=start_at, end=end_at, product_id=product_id,
            category_id=str(category_id) if category_id else None,
            limit=limit, offset=offset,
        )
        return {"items": items, "limit": limit, "offset": offset}
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Sales transaction query failed") from None


@router.get("/sales/analytics", response_model=SalesAnalytics, tags=["sales analytics"])
def sales_analytics(user: InventoryUser, start: date | None = None, end: date | None = None):
    start_at, end_at = _range(start, end)
    try:
        return repository(user).sales_analytics(start=start_at, end=end_at)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Sales analytics query failed") from None


@router.get("/audit-events", response_model=list[AuditEvent], tags=["audit"])
def audit_events(
    user: ManagerUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    event_type: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
):
    if start and end and start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "start must be on or before end")
    try:
        return repository(user).list_audit_events(limit=limit, offset=offset,
            event_type=event_type, start=start, end=end)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Audit query failed") from None


@router.get("/notifications", response_model=list[Notification], tags=["notifications"])
def notifications(
    user: AuthenticatedUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    unread_only: bool = False,
):
    try:
        return repository(user).list_notifications(limit=limit, offset=offset, unread_only=unread_only)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Notification query failed") from None


@router.patch("/notifications/{notification_id}/read", response_model=Notification, tags=["notifications"])
def mark_notification_read(notification_id: UUID, user: AuthenticatedUser):
    try:
        return repository(user).mark_notification_read(str(notification_id))
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found") from None
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Notification update failed") from None


@router.get("/settings", response_model=StoreSettingsView | None, tags=["settings"])
def get_settings(user: AuthenticatedUser):
    try:
        return repository(user).get_store_settings()
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Settings query failed") from None


@router.patch("/settings", response_model=StoreSettingsView, tags=["settings"])
def update_settings(payload: StoreSettings, user: ManagerUser):
    changes = payload.model_dump(exclude_unset=True)
    try:
        return repository(user).update_store_settings(changes, user.id)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Settings update failed") from None


@router.get("/agents/replenishment-workflows", response_model=WorkflowHistoryPage, tags=["agent workflows"])
def workflow_history(
    user: AuthenticatedUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    try:
        return {"items": workflow_run_service.history(user, limit=limit, offset=offset),
                "limit": limit, "offset": offset}
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Workflow history query failed") from None


@router.get("/agents/replenishment-workflows/{workflow_id}/tasks", response_model=list[WorkflowTaskRecord], tags=["agent workflows"])
def workflow_tasks(workflow_id: UUID, user: AuthenticatedUser):
    try:
        record = workflow_run_service.get(workflow_id, user)
        if record is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found")
        tasks = workflow_run_service.get_tasks(workflow_id, user)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Workflow task query failed") from None
    if tasks is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found")
    return tasks
