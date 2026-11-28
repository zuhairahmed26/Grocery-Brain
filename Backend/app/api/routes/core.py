from __future__ import annotations

"""Authenticated Phase 3 product, inventory, sales, forecast and order routes."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.core.config import settings
from app.core.security import AdminUser, AuthenticatedUser, CurrentUser, InventoryUser, ManagerUser
from app.repositories.grocery import GroceryRepository
from app.schemas.core import (ProductCreate, ProductPatch, PurchaseOrderCreate, PurchaseOrderDecision, RoleUpdate,
                              RecommendationRequest, Role, SalesTransactionInput, StockChange)
from app.schemas.platform import ForecastOperationResponse
from app.services import forecasting, inventory, replenishment
from app.services.supabase_client import service_client

router = APIRouter()


def request_repository(user: CurrentUser, *, privileged_roles: tuple[Role, ...] = ()) -> GroceryRepository:
    """Use this user's JWT for reads; attach elevated access only after role checks."""
    if user.db_client is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authenticated database session required")
    if privileged_roles and user.role not in privileged_roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role for privileged database operation")
    return GroceryRepository(
        user.db_client,
        privileged_client=service_client if privileged_roles else None,
    )


def translate_error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "Database operation failed")


@router.get("/auth/me")
def profile(user: AuthenticatedUser):
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role}


@router.get("/auth/users")
def list_users(user: AdminUser):
    return request_repository(user).list_profiles()


@router.patch("/auth/users/{user_id}/role")
def set_user_role(user_id: str, payload: RoleUpdate, user: AdminUser):
    try:
        return request_repository(user, privileged_roles=(Role.ADMIN,)).set_profile_role(
            user_id, payload.role.value, actor_id=user.id)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/products")
def list_products(user: InventoryUser, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    return request_repository(user).list_products(limit, offset)


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, user: ManagerUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return repo.create_product({**payload.model_dump(mode="json"), "created_by": user.id, "updated_by": user.id})
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/products/{product_id}")
def get_product(product_id: str, user: InventoryUser):
    try:
        return inventory.product_lookup(product_id, request_repository(user))
    except Exception as exc:
        raise translate_error(exc) from exc


@router.patch("/products/{product_id}")
def update_product(product_id: str, payload: ProductPatch, user: ManagerUser):
    try:
        values = payload.model_dump(exclude_unset=True, mode="json")
        values.update({"updated_by": user.id})
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return repo.patch_product(product_id, values)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/inventory/{product_id}/availability")
def availability(product_id: str, user: InventoryUser):
    try:
        return inventory.inventory_availability(product_id, request_repository(user))
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/inventory/{product_id}/movements")
def stock_movement(product_id: str, payload: StockChange, user: InventoryUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER, Role.STAFF))
        return inventory.record_stock_change(product_id, payload.quantity_delta, payload.movement_type,
                                             user.id, repo, payload.reference)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/sales")
def record_sales(payload: SalesTransactionInput, user: InventoryUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER, Role.STAFF))
        return repo.insert_sales_transaction(
            payload.sold_at.isoformat(), payload.external_id, user.id,
            [line.model_dump() for line in payload.lines],
        )
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/sales/{product_id}/analysis")
def sales_analysis(product_id: str, user: InventoryUser,
                   start: Optional[date] = None, end: Optional[date] = None):
    try:
        if start and end and start > end:
            raise ValueError("start must be on or before end")
        return inventory.historical_sales_analysis(product_id, start, end, repo=request_repository(user))
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/forecasts/feasibility")
def forecast_feasibility(user: InventoryUser):
    try:
        return forecasting.analyze_source_dataset(settings.dataset_path)
    except Exception as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Unable to inspect configured dataset") from exc


def _calculate_forecast(product_id: str, user: CurrentUser):
    repo = request_repository(user)
    rows = repo.sales_for_product(product_id, None, None)
    daily_totals: dict[date, float] = {}
    for row in rows:
        transaction = row.get("sales_transactions") or {}
        sold_at = transaction.get("sold_at")
        if sold_at:
            day = date.fromisoformat(sold_at[:10])
            daily_totals[day] = daily_totals.get(day, 0) + float(row["quantity"])
    evaluation = forecasting.evaluate_naive_time_baseline(list(daily_totals.items()))
    product = inventory.product_lookup(product_id, repo)
    forecast = {
        "product_id": product["product_id"], "predicted_demand": evaluation["next_prediction"],
        "horizon": "next observation (daily grain assumed)", "model_name": evaluation["model"],
        "metrics": evaluation,
        "limitation": "A naive historical baseline is returned; confidence intervals are unavailable.",
    }
    return forecast, evaluation


@router.get("/forecasts/{product_id}", response_model=ForecastOperationResponse)
def predict_demand(product_id: str, user: InventoryUser):
    """Calculate an ephemeral forecast; repeated GET requests never create rows."""
    try:
        forecast, evaluation = _calculate_forecast(product_id, user)
        return {"forecast": forecast, "evaluation": evaluation, "persisted": False}
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/forecasts/{product_id}", response_model=ForecastOperationResponse, status_code=status.HTTP_201_CREATED)
def create_forecast(product_id: str, user: InventoryUser):
    """Calculate and persist a forecast explicitly through a write operation."""
    try:
        forecast, evaluation = _calculate_forecast(product_id, user)
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER, Role.STAFF))
        product = repo.get_product(product_id)
        if product is None:
            raise LookupError("Product not found")
        record = repo.save_forecast({
            "product_id": product["id"],
            "predicted_demand": forecast["predicted_demand"], "horizon": forecast["horizon"],
            "model_name": forecast["model_name"], "metrics": evaluation,
            "created_by": user.id,
        })
        record["product_id"] = product_id
        record["limitation"] = forecast.get("limitation")
        return {"forecast": record, "evaluation": evaluation, "persisted": True}
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/replenishment/recommendations", status_code=status.HTTP_201_CREATED)
def recommend(payload: RecommendationRequest, user: InventoryUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER, Role.STAFF))
        return replenishment.create_recommendation(
            payload.product_id, user.id, payload.predicted_demand,
            payload.lead_time_days, payload.safety_stock, repo=repo,
        )
    except Exception as exc:
        raise translate_error(exc) from exc


@router.get("/replenishment/recommendations")
def list_recommendations(user: InventoryUser, recommendation_status: Optional[str] = None):
    return request_repository(user).list_recommendations(recommendation_status)


@router.get("/replenishment/purchase-orders")
def list_purchase_orders(user: InventoryUser, order_status: Optional[str] = None):
    return request_repository(user).list_purchase_orders(order_status)


@router.post("/replenishment/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_order(payload: PurchaseOrderCreate, user: ManagerUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return replenishment.create_purchase_order(payload.recommendation_id, user.id, repo=repo)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/replenishment/purchase-orders/{order_id}/approve")
def approve_order(order_id: str, payload: PurchaseOrderDecision, user: ManagerUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return replenishment.decide_purchase_order(order_id, "approved", user.id, payload.reason, repo=repo)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/replenishment/purchase-orders/{order_id}/reject")
def reject_order(order_id: str, payload: PurchaseOrderDecision, user: ManagerUser):
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return replenishment.decide_purchase_order(order_id, "rejected", user.id, payload.reason, repo=repo)
    except Exception as exc:
        raise translate_error(exc) from exc


@router.post("/replenishment/purchase-orders/{order_id}/execute")
def execute_order(order_id: str, user: ManagerUser):
    repo = None
    try:
        repo = request_repository(user, privileged_roles=(Role.ADMIN, Role.MANAGER))
        return replenishment.execute_purchase_order(order_id, user.id, repo=repo)
    except Exception as exc:
        if repo is not None:
            try:
                repo.record_audit_event(
                    actor_id=user.id, event_type="purchase_order.execution_attempt_failed",
                    entity_type="purchase_order", entity_id=order_id,
                    description="Authorized purchase-order execution attempt did not complete",
                    metadata={"outcome": "failed"},
                )
            except Exception:
                pass
        raise translate_error(exc) from exc
