"""Import the supplied CSV into Supabase. Dry-run unless --apply is passed."""

import argparse
from pathlib import Path

import pandas as pd

from app.core.config import settings

REQUIRED = {
    "product_id", "product_name", "category", "supplier_id", "supplier_name",
    "stock_quantity", "reorder_level", "reorder_quantity", "unit_price",
    "date_received", "last_order_date", "expiration_date", "warehouse_location",
    "sales_volume", "inventory_turnover_rate", "status",
}


def prepare(path: Path) -> tuple[list[dict], dict]:
    frame = pd.read_csv(path)
    missing_columns = REQUIRED - set(frame.columns)
    if missing_columns:
        raise ValueError(f"Missing required CSV columns: {sorted(missing_columns)}")
    if frame["product_id"].duplicated().any():
        raise ValueError("product_id must be unique before import")
    rows = []
    for row in frame.to_dict(orient="records"):
        for key, value in list(row.items()):
            if pd.isna(value):
                row[key] = None
            elif isinstance(value, pd.Timestamp):
                row[key] = value.date().isoformat()
            elif hasattr(value, "item"):
                row[key] = value.item()
        rows.append(row)
    chronology = {
        "received_after_last_order": int((pd.to_datetime(frame.date_received) > pd.to_datetime(frame.last_order_date)).sum()),
        "last_order_after_expiration": int((pd.to_datetime(frame.last_order_date) > pd.to_datetime(frame.expiration_date)).sum()),
        "missing_categories": int(frame.category.isna().sum()),
    }
    return rows, chronology


def run(apply: bool = False, batch_size: int = 100) -> dict:
    rows, chronology = prepare(settings.dataset_path)
    if apply:
        # The privileged client is loaded only after the operator explicitly
        # selects --apply; the default dry-run remains offline and read-only.
        from app.services.supabase_client import service_client

        category_rows = service_client.table("categories").select("id,name").execute().data
        category_ids = {item["name"]: item["id"] for item in category_rows}
        missing_categories = sorted({row["category"] for row in rows if row["category"]} - set(category_ids))
        if missing_categories:
            inserted = service_client.table("categories").upsert([{"name": name} for name in missing_categories], on_conflict="name").execute().data
            category_ids.update({item["name"]: item["id"] for item in inserted})
        for row in rows:
            category = row.pop("category")
            row["category_id"] = category_ids.get(category) if category else None
        for index in range(0, len(rows), batch_size):
            service_client.table("products").upsert(rows[index:index + batch_size], on_conflict="product_id").execute()
    return {"rows": len(rows), "applied": apply, "quality_warnings": chronology,
            "sales_history_imported": False,
            "note": "sales_volume is retained as a snapshot field; no dated sales transactions are fabricated"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write rows to Supabase; omitted means dry-run")
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()
    print(run(args.apply, args.batch_size))
