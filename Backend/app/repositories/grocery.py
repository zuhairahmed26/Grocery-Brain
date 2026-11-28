from __future__ import annotations

"""Supabase repository for core GroceryBrain operations."""

from datetime import date, datetime, timezone
from typing import Any, Optional

from supabase import Client

class GroceryRepository:
    """Repository with user-scoped reads and explicitly privileged writes."""

    def __init__(self, user_client: Client, privileged_client: Optional[Client] = None):
        self.user_client = user_client
        self.privileged_client = privileged_client

    def _privileged(self) -> Client:
        if self.privileged_client is None:
            raise RuntimeError("This operation requires an authorized privileged repository")
        return self.privileged_client

    def list_profiles(self) -> list[dict[str, Any]]:
        return self.user_client.table("profiles").select("id,email,display_name,role,created_at").order("created_at").execute().data

    def set_profile_role(self, user_id: str, role: str) -> dict[str, Any]:
        result = self._privileged().table("profiles").update({"role": role, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", user_id).execute()
        if not result.data:
            raise LookupError("Profile not found")
        return result.data[0]

    def create_product(self, values: dict[str, Any]) -> dict[str, Any]:
        values = dict(values)
        category = values.pop("category", None)
        if category:
            category_row = self._privileged().table("categories").upsert({"name": category}, on_conflict="name").execute().data[0]
            values["category_id"] = category_row["id"]
        return self._privileged().table("products").insert(values).execute().data[0]

    def patch_product(self, product_id: str, values: dict[str, Any]) -> dict[str, Any]:
        values = dict(values)
        category = values.pop("category", None) if "category" in values else None
        if category:
            category_row = self._privileged().table("categories").upsert({"name": category}, on_conflict="name").execute().data[0]
            values["category_id"] = category_row["id"]
        result = self._privileged().table("products").update(values).eq("product_id", product_id).execute()
        if not result.data:
            raise LookupError("Product not found")
        return result.data[0]

    def get_product(self, product_id: str) -> Optional[dict[str, Any]]:
        result = self.user_client.table("products").select("*, categories(name)").eq("product_id", product_id).limit(1).execute()
        return result.data[0] if result.data else None

    def list_products(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        result = (
            self.user_client.table("products").select("*, categories(name)").order("product_name")
            .range(offset, offset + limit - 1).execute()
        )
        return result.data

    def update_stock(self, product_id: str, delta: int, movement_type: str, actor_id: str, reference: Optional[str]) -> dict[str, Any]:
        product = self.get_product(product_id)
        if product is None:
            raise LookupError("Product not found")
        new_quantity = int(product["stock_quantity"]) + delta
        if new_quantity < 0:
            raise ValueError("Stock cannot become negative")
        # Database RPC applies the movement and balance atomically.
        return self._privileged().rpc("apply_stock_movement", {
            "p_product_id": product["id"], "p_quantity_delta": delta,
            "p_movement_type": movement_type, "p_actor_id": actor_id,
            "p_reference": reference,
        }).execute().data

    def sales_for_product(self, product_id: str, start: Optional[date], end: Optional[date]) -> list[dict[str, Any]]:
        product = self.get_product(product_id)
        if product is None:
            raise LookupError("Product not found")
        query = self.user_client.table("sales_lines").select("quantity,unit_price,sales_transactions!inner(sold_at)").eq("product_id", product["id"])
        if start:
            query = query.gte("sales_transactions.sold_at", start.isoformat())
        if end:
            query = query.lte("sales_transactions.sold_at", end.isoformat())
        return query.execute().data

    def save_forecast(self, record: dict[str, Any]) -> dict[str, Any]:
        return self._privileged().table("demand_forecasts").insert(record).execute().data[0]

    def insert_sales_transaction(self, sold_at: str, external_id: Optional[str], actor_id: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
        return self._privileged().rpc("record_sales_transaction", {
            "p_sold_at": sold_at, "p_external_id": external_id,
            "p_actor_id": actor_id, "p_lines": lines,
        }).execute().data

    def list_purchase_orders(self, status: Optional[str] = None) -> list[dict[str, Any]]:
        query = self.user_client.table("purchase_orders").select("*, purchase_order_items(*), replenishment_recommendations(*)").order("created_at", desc=True)
        if status:
            query = query.eq("status", status)
        return query.execute().data

    def get_purchase_order(self, order_id: str) -> Optional[dict[str, Any]]:
        result = self.user_client.table("purchase_orders").select("*").eq("id", order_id).limit(1).execute()
        return result.data[0] if result.data else None

    def save_recommendation(self, record: dict[str, Any]) -> dict[str, Any]:
        return self._privileged().table("replenishment_recommendations").insert(record).execute().data[0]

    def get_recommendation(self, recommendation_id: str) -> Optional[dict[str, Any]]:
        result = self.user_client.table("replenishment_recommendations").select("*").eq("id", recommendation_id).limit(1).execute()
        return result.data[0] if result.data else None

    def list_recommendations(self, status: Optional[str] = None) -> list[dict[str, Any]]:
        query = self.user_client.table("replenishment_recommendations").select("*, products(product_id,product_name,status)").order("created_at", desc=True)
        if status:
            query = query.eq("status", status)
        return query.execute().data

    def update_recommendation(self, recommendation_id: str, values: dict[str, Any]) -> dict[str, Any]:
        result = self._privileged().table("replenishment_recommendations").update(values).eq("id", recommendation_id).execute()
        if not result.data:
            raise LookupError("Recommendation not found")
        return result.data[0]

    def create_purchase_order(self, recommendation: dict[str, Any], actor_id: str) -> dict[str, Any]:
        # Database RPC atomically checks approved state and creates the order + item.
        return self._privileged().rpc("create_purchase_order_from_pending_recommendation", {
            "p_recommendation_id": recommendation["id"], "p_actor_id": actor_id,
        }).execute().data

    def decide_purchase_order(self, order_id: str, status: str, actor_id: str, reason: Optional[str]) -> dict[str, Any]:
        return self._privileged().rpc("decide_purchase_order", {
            "p_order_id": order_id, "p_decision": status, "p_actor_id": actor_id,
            "p_reason": reason,
        }).execute().data
