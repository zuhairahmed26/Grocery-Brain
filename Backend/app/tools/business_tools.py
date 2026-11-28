from __future__ import annotations

"""Stable typed tool functions reusable by future CrewAI agents."""

from datetime import date
from typing import Optional

from app.core.security import CurrentUser
from app.repositories.grocery import GroceryRepository
from app.schemas.core import Role
from app.services.supabase_client import service_client
from app.services import forecasting, inventory, replenishment


def _repository_for(user: CurrentUser, *, privileged_roles: tuple[Role, ...] = ()) -> GroceryRepository:
    if user.db_client is None:
        raise PermissionError("An authenticated user database session is required")
    if privileged_roles and user.role not in privileged_roles:
        raise PermissionError("User role is not authorized for this privileged tool")
    return GroceryRepository(
        user.db_client,
        privileged_client=service_client if privileged_roles else None,
    )


def product_lookup_tool(user: CurrentUser, product_id: str) -> dict:
    return inventory.product_lookup(product_id, _repository_for(user))


def inventory_check_tool(user: CurrentUser, product_id: str) -> dict:
    return inventory.inventory_availability(product_id, _repository_for(user))


def sales_analysis_tool(user: CurrentUser, product_id: str,
                        start: Optional[date] = None, end: Optional[date] = None) -> dict:
    return inventory.historical_sales_analysis(product_id, start, end, repo=_repository_for(user))


def demand_prediction_tool(user: CurrentUser, product_id: str) -> dict:
    rows = _repository_for(user).sales_for_product(product_id, None, None)
    totals: dict[date, float] = {}
    for row in rows:
        sold_at = (row.get("sales_transactions") or {}).get("sold_at")
        if sold_at:
            day = date.fromisoformat(sold_at[:10])
            totals[day] = totals.get(day, 0) + float(row["quantity"])
    result = forecasting.evaluate_naive_time_baseline(list(totals.items()))
    return {"product_id": product_id, **result}


def reorder_calculation_tool(user: CurrentUser, product_id: str, predicted_demand: Optional[float] = None,
                             safety_stock: Optional[int] = None) -> dict:
    repo = _repository_for(user)
    product = inventory.product_lookup(product_id, repo)
    store_settings = repo.get_store_settings() or {}
    resolved_safety = safety_stock if safety_stock is not None else store_settings.get("safety_stock_units")
    threshold = store_settings.get("approval_cost_threshold")
    return replenishment.calculate_reorder(
        product, predicted_demand, safety_stock=resolved_safety,
        minimum_order_quantity=store_settings.get("minimum_order_quantity"),
        approval_cost_threshold=float(threshold) if threshold is not None else None,
    )


def recommendation_validation_tool(user: CurrentUser, product_id: str, proposal: dict) -> dict:
    product = inventory.product_lookup(product_id, _repository_for(user))
    return replenishment.validate_recommendation(product, proposal)


def recommendation_creation_tool(user: CurrentUser, product_id: str,
                                 predicted_demand: Optional[float] = None) -> dict:
    repo = _repository_for(user, privileged_roles=(Role.ADMIN, Role.MANAGER, Role.STAFF))
    return replenishment.create_recommendation(product_id, user.id, predicted_demand, repo=repo)


def purchase_order_creation_tool(user: CurrentUser, recommendation_id: str) -> dict:
    repo = _repository_for(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
    return replenishment.create_purchase_order(recommendation_id, user.id, repo=repo)


def approval_status_tool(user: CurrentUser, order_id: str) -> Optional[dict]:
    repo = _repository_for(user)
    return next((order for order in repo.list_purchase_orders() if order["id"] == order_id), None)


def purchase_order_execution_tool(user: CurrentUser, order_id: str) -> dict:
    repo = _repository_for(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
    return replenishment.execute_purchase_order(order_id, user.id, repo=repo)
