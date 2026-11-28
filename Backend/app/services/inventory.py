from __future__ import annotations

"""Reusable product, inventory, and sales operations."""

from datetime import date
from typing import Optional

from app.repositories.grocery import GroceryRepository


def product_lookup(product_id: str, repo: GroceryRepository) -> dict:
    product = repo.get_product(product_id)
    if product is None:
        raise LookupError("Product not found")
    return product


def inventory_availability(product_id: str, repo: GroceryRepository) -> dict:
    product = product_lookup(product_id, repo)
    stock = int(product["stock_quantity"])
    threshold = int(product["reorder_level"])
    return {"product_id": product_id, "available": stock, "reorder_level": threshold,
            "below_reorder_level": stock < threshold, "status": product["status"]}


def record_stock_change(product_id: str, delta: int, movement_type: str, actor_id: str,
                        repo: GroceryRepository, reference: Optional[str] = None) -> dict:
    if movement_type in {"receipt", "return"} and delta <= 0:
        raise ValueError("Receipts and returns require a positive quantity delta")
    if movement_type == "write_off" and delta >= 0:
        raise ValueError("Write-offs require a negative quantity delta")
    if delta == 0:
        raise ValueError("Quantity delta cannot be zero")
    return repo.update_stock(product_id, delta, movement_type, actor_id, reference)


def historical_sales_analysis(product_id: str, start: Optional[date] = None, end: Optional[date] = None,
                              *, repo: GroceryRepository) -> dict:
    rows = repo.sales_for_product(product_id, start, end)
    quantities = [float(row["quantity"]) for row in rows]
    revenue = sum(float(row["quantity"]) * float(row["unit_price"]) for row in rows)
    return {"product_id": product_id, "transaction_lines": len(rows),
            "units_sold": sum(quantities), "average_units_per_line": sum(quantities) / len(quantities) if rows else 0,
            "gross_sales": revenue, "period_start": start, "period_end": end}
