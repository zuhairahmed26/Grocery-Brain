from __future__ import annotations

"""Deterministic replenishment proposal and purchase-order lifecycle logic."""

from typing import Optional

from app.core.config import settings
from app.repositories.grocery import GroceryRepository


def calculate_reorder(product: dict, predicted_demand: Optional[float] = None,
                      lead_time_days: Optional[int] = None, safety_stock: Optional[int] = None,
                      minimum_order_quantity: int | None = None,
                      approval_cost_threshold: float | None = None) -> dict:
    stock = int(product["stock_quantity"])
    threshold = int(product["reorder_level"])
    base_qty = int(product["reorder_quantity"])
    safety = settings.safety_stock_units if safety_stock is None else safety_stock
    reasons = [f"Current stock is {stock}; reorder threshold is {threshold}."]
    if str(product["status"]).lower() == "discontinued":
        quantity = 0
        reasons.append("Product is discontinued; replenishment is blocked.")
    elif str(product["status"]).lower() == "backordered":
        quantity = 0
        reasons.append("Product is backordered; supplier availability must be resolved first.")
    elif stock >= threshold and (predicted_demand is None or predicted_demand + safety <= stock):
        quantity = 0
        reasons.append("Stock is at or above threshold and covers the supplied demand estimate.")
    else:
        target = max(threshold, int(predicted_demand or 0)) + safety
        quantity = max(base_qty, target - stock)
        quantity = max(quantity, settings.minimum_order_quantity if minimum_order_quantity is None else minimum_order_quantity)
        reasons.append(f"Proposed quantity is max(source reorder quantity {base_qty}, target {target} − stock {stock}).")
        if lead_time_days is not None:
            reasons.append(f"Lead time of {lead_time_days} day(s) was recorded; no dated demand rate exists to scale it.")
        if predicted_demand is None:
            reasons.append("No forecast supplied; source reorder quantity and threshold were used.")
    unit_price = float(product["unit_price"])
    estimated_cost = round(quantity * unit_price, 2)
    approval_threshold = settings.approval_cost_threshold if approval_cost_threshold is None else approval_cost_threshold
    if quantity > 0 and estimated_cost >= approval_threshold:
        reasons.append("The provisional value estimate meets the configured high-value review threshold.")
    return {"product_id": product["product_id"], "current_stock": stock,
            "reorder_level": threshold, "recommended_quantity": quantity,
            "estimated_cost": estimated_cost,
            "requires_approval": quantity > 0,
            "reasoning": reasons}


def validate_recommendation(product: dict, recommendation: dict) -> dict:
    issues = []
    quantity = int(recommendation["recommended_quantity"])
    if str(product["status"]).lower() in {"discontinued", "backordered"} and quantity > 0:
        issues.append(f"Product status {product['status']} blocks ordering.")
    if quantity < 0:
        issues.append("Order quantity cannot be negative.")
    if quantity > 0 and not product.get("supplier_id"):
        issues.append("Supplier is not assigned.")
    if quantity > 0:
        recommendation["requires_approval"] = True
    return {"valid": not issues, "requires_approval": bool(recommendation["requires_approval"]), "issues": issues}


def create_recommendation(product_id: str, actor_id: str, predicted_demand: Optional[float] = None,
                          lead_time_days: Optional[int] = None, safety_stock: Optional[int] = None,
                          *, repo: GroceryRepository) -> dict:
    product = repo.get_product(product_id)
    if product is None:
        raise LookupError("Product not found")
    store_settings = repo.get_store_settings() or {}
    resolved_safety = safety_stock if safety_stock is not None else store_settings.get("safety_stock_units")
    minimum_order_quantity = store_settings.get("minimum_order_quantity")
    approval_cost_threshold = store_settings.get("approval_cost_threshold")
    proposal = calculate_reorder(product, predicted_demand, lead_time_days, resolved_safety,
        minimum_order_quantity, float(approval_cost_threshold) if approval_cost_threshold is not None else None)
    validation = validate_recommendation(product, proposal)
    if not validation["valid"]:
        raise ValueError("Recommendation failed validation: " + "; ".join(validation["issues"]))
    if proposal["recommended_quantity"] == 0:
        return {**proposal, "id": None, "status": "not_required", "validation": validation}
    saved = repo.save_recommendation({
        "product_id": product["id"], "recommended_quantity": proposal["recommended_quantity"],
        "estimated_cost": proposal["estimated_cost"], "reasoning": proposal["reasoning"],
        "predicted_demand": predicted_demand,
        "safety_stock": settings.safety_stock_units if resolved_safety is None else resolved_safety,
        "calculation_inputs": {"current_stock": proposal["current_stock"],
                               "reorder_level": proposal["reorder_level"],
                               "lead_time_days": lead_time_days,
                               "minimum_order_quantity": minimum_order_quantity or settings.minimum_order_quantity,
                               "approval_cost_threshold": approval_cost_threshold or settings.approval_cost_threshold},
        "status": "pending_approval",
        "requires_approval": True,
        "created_by": actor_id,
    })
    return {**proposal, "id": saved["id"], "status": saved["status"], "validation": validation}


def create_purchase_order(recommendation_id: str, actor_id: str,
                          *, repo: GroceryRepository) -> dict:
    recommendation = repo.get_recommendation(recommendation_id)
    if recommendation is None:
        raise LookupError("Recommendation not found")
    if recommendation["status"] != "pending_approval":
        raise ValueError("Purchase orders can only be created from a pending recommendation")
    return repo.create_purchase_order(recommendation, actor_id)


def decide_purchase_order(order_id: str, decision: str, actor_id: str, reason: Optional[str],
                          *, repo: GroceryRepository) -> dict:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected")
    order = repo.get_purchase_order(order_id)
    if order is None:
        raise LookupError("Purchase order not found")
    if order["status"] != "pending_approval":
        raise ValueError("Only pending purchase orders may be approved or rejected")
    return repo.decide_purchase_order(order_id, decision, actor_id, reason)


def execute_purchase_order(order_id: str, actor_id: str,
                           *, repo: GroceryRepository) -> dict:
    order = repo.get_purchase_order(order_id)
    if order is None:
        raise LookupError("Purchase order not found")
    if order["status"] != "approved" or not order.get("approved_by"):
        raise ValueError("Purchase order must be approved before execution")
    return repo.decide_purchase_order(order_id, "executed", actor_id, "Executed after mandatory approval")
