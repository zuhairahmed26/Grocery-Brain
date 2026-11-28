"""API contracts for the Phase 3 core services."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Role(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    STAFF = "staff"


class RoleUpdate(BaseModel):
    role: Role


class Product(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    product_name: str
    category: Optional[str] = None
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    stock_quantity: int = Field(ge=0)
    reorder_level: int = Field(ge=0)
    reorder_quantity: int = Field(ge=0)
    unit_price: float = Field(ge=0)
    expiration_date: Optional[date] = None
    sales_volume: int = Field(ge=0)
    inventory_turnover_rate: int = Field(ge=0)
    status: str


class ProductCreate(BaseModel):
    product_id: str = Field(min_length=1, max_length=80)
    product_name: str = Field(min_length=1, max_length=250)
    category: Optional[str] = Field(default=None, max_length=120)
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    warehouse_location: Optional[str] = None
    stock_quantity: int = Field(ge=0)
    reorder_level: int = Field(ge=0)
    reorder_quantity: int = Field(ge=0)
    unit_price: float = Field(ge=0)
    expiration_date: Optional[date] = None
    sales_volume: int = Field(default=0, ge=0)
    inventory_turnover_rate: float = Field(default=0, ge=0)
    status: str = Field(pattern="^(Active|Backordered|Discontinued)$")


class ProductPatch(BaseModel):
    product_name: Optional[str] = Field(default=None, min_length=1, max_length=250)
    category: Optional[str] = Field(default=None, max_length=120)
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    reorder_level: Optional[int] = Field(default=None, ge=0)
    reorder_quantity: Optional[int] = Field(default=None, ge=0)
    unit_price: Optional[float] = Field(default=None, ge=0)
    expiration_date: Optional[date] = None
    status: Optional[str] = Field(default=None, pattern="^(Active|Backordered|Discontinued)$")


class StockChange(BaseModel):
    quantity_delta: int
    movement_type: str = Field(pattern="^(receipt|adjustment|return|write_off)$")
    reference: Optional[str] = Field(default=None, max_length=120)


class RecommendationRequest(BaseModel):
    product_id: str
    predicted_demand: Optional[float] = Field(default=None, ge=0)
    lead_time_days: Optional[int] = Field(default=None, ge=0)
    safety_stock: Optional[int] = Field(default=None, ge=0)


class Recommendation(BaseModel):
    product_id: str
    current_stock: int
    reorder_level: int
    recommended_quantity: int
    estimated_cost: float
    requires_approval: bool
    reasoning: list[str]
    status: str = "pending_validation"


class ValidationResult(BaseModel):
    valid: bool
    requires_approval: bool
    issues: list[str]


class PurchaseOrderDecision(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=1000)


class PurchaseOrderCreate(BaseModel):
    recommendation_id: str


class SalesLineInput(BaseModel):
    product_id: str
    quantity: int = Field(gt=0)
    unit_price: float = Field(ge=0)


class SalesTransactionInput(BaseModel):
    sold_at: datetime
    external_id: Optional[str] = None
    lines: list[SalesLineInput] = Field(min_length=1)

    @field_validator("sold_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("sold_at must include a timezone offset")
        return value


class ForecastRecord(BaseModel):
    product_id: str
    predicted_demand: float
    horizon: str
    model_name: str
    created_at: datetime
    limitation: str
