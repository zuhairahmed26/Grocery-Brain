"""Bind existing Phase 3 business tools to an authenticated CrewAI run."""

import json
from dataclasses import dataclass
from typing import Any, Callable, Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field, PrivateAttr

from app.core.security import CurrentUser
from app.schemas.core import Role
from app.tools import business_tools


class ProductIdArgs(BaseModel):
    product_id: str = Field(min_length=1)


class SalesAnalysisArgs(ProductIdArgs):
    start: str | None = None
    end: str | None = None


class DemandPredictionArgs(ProductIdArgs):
    pass


class ReorderCalculationArgs(ProductIdArgs):
    predicted_demand: float | None = Field(default=None, ge=0)
    safety_stock: int | None = Field(default=None, ge=0)


class RecommendationValidationArgs(ProductIdArgs):
    proposal: dict[str, Any]


class RecommendationCreationArgs(ProductIdArgs):
    predicted_demand: float | None = Field(default=None, ge=0)


class RecommendationIdArgs(BaseModel):
    recommendation_id: str = Field(min_length=1)


class OrderIdArgs(BaseModel):
    order_id: str = Field(min_length=1)


@dataclass(frozen=True)
class BusinessToolDefinition:
    key: str
    description: str
    args_schema: Type[BaseModel]
    handler: Callable[..., Any]
    allowed_roles: frozenset[Role]


_INVENTORY_ROLES = frozenset({Role.ADMIN, Role.MANAGER, Role.STAFF})
_MANAGER_ROLES = frozenset({Role.ADMIN, Role.MANAGER})

BUSINESS_TOOL_DEFINITIONS: dict[str, BusinessToolDefinition] = {
    "product_lookup": BusinessToolDefinition(
        "product_lookup", "Look up a product visible to the authenticated user.",
        ProductIdArgs, business_tools.product_lookup_tool, _INVENTORY_ROLES,
    ),
    "inventory_check": BusinessToolDefinition(
        "inventory_check", "Read current stock and reorder threshold.",
        ProductIdArgs, business_tools.inventory_check_tool, _INVENTORY_ROLES,
    ),
    "sales_analysis": BusinessToolDefinition(
        "sales_analysis", "Analyze authorized historical sales for a product.",
        SalesAnalysisArgs, business_tools.sales_analysis_tool, _INVENTORY_ROLES,
    ),
    "demand_prediction": BusinessToolDefinition(
        "demand_prediction", "Get a demand estimate from the existing forecasting service.",
        DemandPredictionArgs, business_tools.demand_prediction_tool, _INVENTORY_ROLES,
    ),
    "reorder_calculation": BusinessToolDefinition(
        "reorder_calculation", "Calculate a deterministic reorder proposal.",
        ReorderCalculationArgs, business_tools.reorder_calculation_tool, _INVENTORY_ROLES,
    ),
    "recommendation_validation": BusinessToolDefinition(
        "recommendation_validation", "Validate a proposed recommendation against business rules.",
        RecommendationValidationArgs, business_tools.recommendation_validation_tool, _INVENTORY_ROLES,
    ),
    "recommendation_creation": BusinessToolDefinition(
        "recommendation_creation", "Save a validated replenishment recommendation for review.",
        RecommendationCreationArgs, business_tools.recommendation_creation_tool, _INVENTORY_ROLES,
    ),
    "purchase_order_creation": BusinessToolDefinition(
        "purchase_order_creation", "Create a purchase-order draft from a pending recommendation.",
        RecommendationIdArgs, business_tools.purchase_order_creation_tool, _MANAGER_ROLES,
    ),
    "approval_status": BusinessToolDefinition(
        "approval_status", "Read the current approval status of a purchase order.",
        OrderIdArgs, business_tools.approval_status_tool, _INVENTORY_ROLES,
    ),
}


class BoundBusinessTool(BaseTool):
    """CrewAI wrapper with the authenticated user hidden from the LLM schema."""

    args_schema: Type[BaseModel]
    _handler: Callable[..., Any] = PrivateAttr()
    _user: CurrentUser = PrivateAttr()

    def __init__(self, *, user: CurrentUser, definition: BusinessToolDefinition):
        super().__init__(
            name=definition.key,
            description=definition.description,
            args_schema=definition.args_schema,
        )
        self._user = user
        self._handler = definition.handler

    def _run(self, **kwargs: Any) -> str:
        result = self._handler(self._user, **kwargs)
        if isinstance(result, BaseModel):
            result = result.model_dump(mode="json")
        return json.dumps(result, default=str, ensure_ascii=False)


def build_business_tools(
    user: CurrentUser,
    tool_keys: tuple[str, ...] | list[str],
) -> list[BaseTool]:
    """Create only role-permitted tool wrappers bound to the current request."""
    if user.db_client is None:
        raise PermissionError("Authenticated user database context is required for agent tools")
    unknown = set(tool_keys) - BUSINESS_TOOL_DEFINITIONS.keys()
    if unknown:
        raise ValueError(f"Unknown GroceryBrain business tool keys: {sorted(unknown)}")

    tools = []
    for key in tool_keys:
        definition = BUSINESS_TOOL_DEFINITIONS[key]
        if user.role not in definition.allowed_roles:
            continue
        tools.append(BoundBusinessTool(user=user, definition=definition))
    return tools
