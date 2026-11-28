"""Contracts for Stage 2 platform endpoints."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.crew import WorkflowRunView


class DashboardMetrics(BaseModel):
    model_config = ConfigDict(extra="allow")

    total_products: int
    inventory_value: float
    low_stock_products: int
    out_of_stock_products: int
    in_stock_products: int
    stock_availability_percent: float | None
    critical_stock_products: int | None
    expiry_risk_products: int | None
    expiry_risk_days: int | None
    pending_recommendations: int
    purchase_orders_by_status: dict[str, int]
    sales_metrics: dict[str, Any]
    comparison_available: bool
    previous_period_sales_metrics: dict[str, Any] | None = None
    historical_comparison_limitation: str | None = None


class ForecastOperationResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    forecast: "ForecastPayload"
    evaluation: dict[str, Any]
    persisted: bool


class ForecastPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: UUID | None = None
    product_id: str
    predicted_demand: float
    horizon: str
    model_name: str
    metrics: dict[str, Any]
    limitation: str | None = None
    created_at: datetime | None = None


class SalesTransactionPage(BaseModel):
    model_config = ConfigDict(extra="allow")

    items: list[dict[str, Any]]
    limit: int
    offset: int


class WorkflowHistoryPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[WorkflowRunView]
    limit: int
    offset: int


class SalesAnalytics(BaseModel):
    model_config = ConfigDict(extra="allow")

    units_sold: float
    revenue: float
    transactions: int
    daily_series: list[dict[str, Any]]
    product_summaries: list[dict[str, Any]]
    category_summaries: list[dict[str, Any]]


class StoreSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_name: str | None = Field(default=None, max_length=200)
    currency_code: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    timezone_name: str | None = Field(default=None, max_length=80)
    critical_stock_threshold: int | None = Field(default=None, ge=0)
    expiry_warning_days: int | None = Field(default=None, ge=0)
    safety_stock_units: int | None = Field(default=None, ge=0)
    minimum_order_quantity: int | None = Field(default=None, ge=1)
    approval_cost_threshold: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def require_one_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one setting must be supplied")
        return self

    @model_validator(mode="after")
    def timezone_must_exist(self):
        if self.timezone_name:
            try:
                ZoneInfo(self.timezone_name)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("timezone_name must be a recognized IANA timezone") from None
        return self


class StoreSettingsView(StoreSettings):
    model_config = ConfigDict(extra="allow")

    id: bool
    updated_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: UUID
    user_id: UUID | None
    event_type: str
    entity_type: str
    entity_id: str | None
    description: str
    metadata: dict[str, Any]
    created_at: datetime


class Notification(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: UUID
    user_id: UUID
    event_type: str
    title: str
    body: str
    entity_type: str | None
    entity_id: str | None
    metadata: dict[str, Any]
    read_at: datetime | None
    created_at: datetime


class WorkflowTaskRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: UUID
    workflow_id: UUID
    task_key: str
    agent_name: str
    sequence_number: int
    status: str
    output: dict[str, Any] | None
    failure: dict[str, Any] | None
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
