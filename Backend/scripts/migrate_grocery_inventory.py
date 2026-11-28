"""Migrate legacy grocery_inventory rows into the application catalog.

Read-only validation is the default. Pass --apply to upsert categories and
products after all source rows have passed validation.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.supabase_client import service_client


SOURCE_TABLE = "grocery_inventory"
PAGE_SIZE = 500
DEFAULT_BATCH_SIZE = 100
PRODUCT_FIELDS = (
    "product_id",
    "product_name",
    "supplier_id",
    "supplier_name",
    "stock_quantity",
    "reorder_level",
    "reorder_quantity",
    "unit_price",
    "date_received",
    "last_order_date",
    "expiration_date",
    "warehouse_location",
    "sales_volume",
    "inventory_turnover_rate",
    "status",
)
REQUIRED_SOURCE_FIELDS = set(PRODUCT_FIELDS) | {"category"}
INTEGER_FIELDS = ("stock_quantity", "reorder_level", "reorder_quantity", "sales_volume")
NUMERIC_FIELDS = ("unit_price", "inventory_turnover_rate")
DATE_FIELDS = ("date_received", "last_order_date", "expiration_date")
ALLOWED_STATUSES = {"Active", "Backordered", "Discontinued"}


class MigrationError(RuntimeError):
    """Raised when the migration cannot safely continue."""


def _read_all(table: str, columns: str = "*") -> tuple[list[dict[str, Any]], int]:
    """Read a complete table with bounded PostgREST page sizes."""
    rows: list[dict[str, Any]] = []
    offset = 0
    expected_count: int | None = None
    while expected_count is None or offset < expected_count:
        response = (
            service_client.table(table)
            .select(columns, count="exact" if expected_count is None else None)
            .range(offset, offset + PAGE_SIZE - 1)
            .execute()
        )
        if expected_count is None:
            expected_count = response.count
            if expected_count is None:
                raise MigrationError(f"Could not obtain exact count for {table}.")
        batch = response.data or []
        rows.extend(batch)
        offset += len(batch)
        if not batch:
            break
    return rows, expected_count


def _valid_date(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, datetime):
        return True
    if isinstance(value, date):
        return True
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _numeric(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def validate_source(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate all source rows without normalizing or altering source values."""
    invalid_by_field: Counter[str] = Counter()
    examples: list[dict[str, str]] = []
    seen: Counter[str] = Counter()
    missing_categories = 0
    date_order_warnings = Counter()
    for index, row in enumerate(rows):
        missing_fields = REQUIRED_SOURCE_FIELDS - set(row)
        for field in missing_fields:
            invalid_by_field[f"missing_column:{field}"] += 1
        product_id = row.get("product_id")
        if not isinstance(product_id, str) or not product_id.strip():
            invalid_by_field["product_id"] += 1
        else:
            seen[product_id] += 1
        for field in ("product_name", "status"):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                invalid_by_field[field] += 1
        category = row.get("category")
        if category is None or (isinstance(category, str) and not category.strip()):
            missing_categories += 1
        elif not isinstance(category, str):
            invalid_by_field["category"] += 1
        for field in INTEGER_FIELDS:
            value = _numeric(row.get(field))
            if value is None or value < 0 or value > 2_147_483_647 or value != value.to_integral_value():
                invalid_by_field[field] += 1
        for field in NUMERIC_FIELDS:
            value = _numeric(row.get(field))
            # Target columns are NUMERIC(12,2) and NUMERIC(12,3).
            if value is None or value < 0 or value >= Decimal("10000000000"):
                invalid_by_field[field] += 1
        for field in DATE_FIELDS:
            if not _valid_date(row.get(field)):
                invalid_by_field[field] += 1
        if row.get("status") not in ALLOWED_STATUSES:
            invalid_by_field["status_allowed_values"] += 1
        parsed_dates = {}
        for field in DATE_FIELDS:
            raw_date = row.get(field)
            if _valid_date(raw_date) and raw_date is not None:
                parsed_dates[field] = raw_date.date() if isinstance(raw_date, datetime) else (
                    raw_date if isinstance(raw_date, date) else date.fromisoformat(raw_date)
                )
        if len(parsed_dates) == len(DATE_FIELDS):
            if parsed_dates["date_received"] > parsed_dates["last_order_date"]:
                date_order_warnings["received_after_last_order"] += 1
            if parsed_dates["last_order_date"] > parsed_dates["expiration_date"]:
                date_order_warnings["last_order_after_expiration"] += 1
        if invalid_by_field and len(examples) < 20:
            examples.append({"row": str(index + 1), "product_id": str(product_id or "<missing>"),
                             "issue": "One or more fields failed validation"})

    duplicate_ids = {product_id: count for product_id, count in seen.items() if count > 1}
    return {
        "source_records": len(rows),
        "unique_product_ids": len(seen),
        "duplicate_product_id_values": len(duplicate_ids),
        "duplicate_product_id_rows": sum(count - 1 for count in duplicate_ids.values()),
        "missing_categories": missing_categories,
        "date_order_warnings": dict(sorted(date_order_warnings.items())),
        "invalid_value_counts": dict(sorted(invalid_by_field.items())),
        "invalid_row_examples": examples,
        "valid": not duplicate_ids and not invalid_by_field,
    }


def _target_rows(table: str, columns: str) -> list[dict[str, Any]]:
    rows, _ = _read_all(table, columns)
    return rows


def _category_ids() -> dict[str, str]:
    return {row["name"]: row["id"] for row in _target_rows("categories", "id,name")}


def _mapped_products(rows: list[dict[str, Any]], categories: dict[str, str]) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    for source in rows:
        target = {field: source[field] for field in PRODUCT_FIELDS}
        category = source.get("category")
        target["category_id"] = categories.get(category) if category else None
        mapped.append(target)
    return mapped


def _chunks(rows: list[dict[str, Any]], size: int):
    for offset in range(0, len(rows), size):
        yield offset // size + 1, rows[offset:offset + size]


def _verify_after_apply(source_rows: list[dict[str, Any]]) -> dict[str, Any]:
    refreshed_source, source_count = _read_all(SOURCE_TABLE)
    destination, destination_count = _read_all("products", "product_id")
    source_ids = {row["product_id"] for row in refreshed_source}
    destination_ids = {row["product_id"] for row in destination}
    expected_ids = {row["product_id"] for row in source_rows}
    return {
        "source_count_after": source_count,
        "destination_products_count_after": destination_count,
        "source_product_ids_missing_from_destination": len(source_ids - destination_ids),
        "expected_ids_missing_from_destination": len(expected_ids - destination_ids),
        "destination_product_ids_not_in_source": len(destination_ids - source_ids),
        "source_changed_during_migration": source_ids != expected_ids or source_count != len(source_rows),
    }


def run(*, apply: bool = False, batch_size: int = DEFAULT_BATCH_SIZE) -> dict[str, Any]:
    if batch_size < 1 or batch_size > 500:
        raise ValueError("batch_size must be between 1 and 500")
    try:
        source_rows, source_count = _read_all(SOURCE_TABLE)
        validation = validate_source(source_rows)
        if source_count != len(source_rows):
            validation["valid"] = False
            validation["invalid_value_counts"]["source_count_changed_during_read"] = 1

        target_products = _target_rows("products", "product_id")
        target_categories = _category_ids()
        source_ids = {row.get("product_id") for row in source_rows if isinstance(row.get("product_id"), str)}
        collisions = source_ids & {row["product_id"] for row in target_products}
        category_names = {row["category"] for row in source_rows
                          if isinstance(row.get("category"), str) and row["category"].strip()}
        categories_to_add = sorted(category_names - set(target_categories))
        report: dict[str, Any] = {
            **validation,
            "source_count_reported_by_database": source_count,
            "destination_products_before": len(target_products),
            "destination_categories_before": len(target_categories),
            "existing_product_id_collisions_to_upsert": len(collisions),
            "source_category_names": len(category_names),
            "source_categories_missing_from_destination": len(categories_to_add),
            "mode": "apply" if apply else "dry-run",
            "sales_transactions_or_lines_created": False,
        }
        if not validation["valid"]:
            report["applied"] = False
            report["blocked_reason"] = "Source validation failed; no target writes were attempted."
            return report
        if not source_rows:
            report["valid"] = False
            report["applied"] = False
            report["blocked_reason"] = "The source table is empty; no migration was attempted."
            return report
        if not apply:
            report["expected_products_to_upsert"] = len(source_rows)
            report["expected_categories_to_upsert"] = len(category_names)
            report["applied"] = False
            return report

        for batch_number, batch in _chunks([{"name": name} for name in sorted(category_names)], batch_size):
            try:
                service_client.table("categories").upsert(batch, on_conflict="name").execute()
            except Exception as exc:
                raise MigrationError(f"Category upsert failed in batch {batch_number} ({len(batch)} rows).") from exc
        category_map = _category_ids()
        unresolved = sorted(category_names - set(category_map))
        if unresolved:
            raise MigrationError(f"Could not resolve {len(unresolved)} source category name(s) after upsert.")
        products = _mapped_products(source_rows, category_map)
        for batch_number, batch in _chunks(products, batch_size):
            try:
                service_client.table("products").upsert(batch, on_conflict="product_id").execute()
            except Exception as exc:
                raise MigrationError(f"Product upsert failed in batch {batch_number} ({len(batch)} rows).") from exc
        report["applied"] = True
        report["verification"] = _verify_after_apply(source_rows)
        return report
    except MigrationError:
        raise
    except Exception as exc:
        raise MigrationError(f"Migration stopped during read/validation: {type(exc).__name__}.") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Upsert validated source rows; default is read-only dry-run")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE,
                        help=f"Rows per upsert batch (1-500; default {DEFAULT_BATCH_SIZE})")
    args = parser.parse_args()
    try:
        report = run(apply=args.apply, batch_size=args.batch_size)
    except (MigrationError, ValueError) as exc:
        parser.exit(2, f"Migration failed: {exc}\n")
    print(json.dumps(report, indent=2, default=str))
    return 0 if report.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
