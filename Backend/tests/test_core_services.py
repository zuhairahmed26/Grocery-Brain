"""Unit tests for deterministic Phase 3 services."""

import unittest
from datetime import date, timedelta
from unittest.mock import MagicMock

from fastapi import HTTPException

from app.services.forecasting import InsufficientSalesHistory, evaluate_naive_time_baseline
from app.services.replenishment import (calculate_reorder, execute_purchase_order,
                                        validate_recommendation)
from app.core.security import CurrentUser, require_roles
from app.schemas.core import Role
from app.core.config import settings
from app.services.forecasting import analyze_source_dataset
from scripts.import_dataset import prepare


def sample_product(**overrides):
    product = {
        "product_id": "SKU-1", "stock_quantity": 24, "reorder_level": 50,
        "reorder_quantity": 120, "unit_price": 4.5, "status": "Active",
        "supplier_id": "SUP-1",
    }
    return {**product, **overrides}


class ReplenishmentTests(unittest.TestCase):
    def test_calculates_quantity_from_demand_threshold_stock_and_buffer(self):
        proposal = calculate_reorder(sample_product(), predicted_demand=138, safety_stock=6)
        self.assertEqual(proposal["recommended_quantity"], 120)
        self.assertEqual(proposal["estimated_cost"], 540.0)
        self.assertTrue(proposal["requires_approval"])

    def test_does_not_order_discontinued_or_backordered_products(self):
        for product_status in ("Discontinued", "Backordered"):
            with self.subTest(product_status=product_status):
                proposal = calculate_reorder(sample_product(status=product_status), predicted_demand=200)
                self.assertEqual(proposal["recommended_quantity"], 0)

    def test_no_order_when_stock_covers_threshold_and_demand(self):
        proposal = calculate_reorder(sample_product(stock_quantity=80), predicted_demand=60)
        self.assertEqual(proposal["recommended_quantity"], 0)

    def test_validator_blocks_discontinued_order(self):
        proposal = calculate_reorder(sample_product(status="Discontinued"), predicted_demand=100)
        self.assertTrue(validate_recommendation(sample_product(status="Discontinued"), proposal)["valid"])
        invalid = validate_recommendation(sample_product(status="Discontinued"), {**proposal, "recommended_quantity": 5})
        self.assertFalse(invalid["valid"])

    def test_execution_is_rejected_without_approved_order(self):
        repository_mock = MagicMock()
        repository_mock.get_purchase_order.return_value = {"id": "PO-1", "status": "pending_approval"}
        with self.assertRaisesRegex(ValueError, "approved before execution"):
            execute_purchase_order("PO-1", "user-1", repo=repository_mock)
        repository_mock.decide_purchase_order.assert_not_called()


class AuthorizationTests(unittest.TestCase):
    def test_staff_is_denied_manager_only_action(self):
        staff = CurrentUser(id="user-1", email="staff@example.test", role=Role.STAFF)
        manager_dependency = require_roles(Role.ADMIN, Role.MANAGER)
        with self.assertRaises(HTTPException) as error:
            manager_dependency(staff)
        self.assertEqual(error.exception.status_code, 403)

    def test_manager_is_allowed_manager_action(self):
        manager = CurrentUser(id="user-2", email="manager@example.test", role=Role.MANAGER)
        manager_dependency = require_roles(Role.ADMIN, Role.MANAGER)
        self.assertEqual(manager_dependency(manager), manager)


class ForecastBaselineTests(unittest.TestCase):
    def test_dataset_is_not_misrepresented_as_sales_history(self):
        report = analyze_source_dataset(settings.dataset_path)
        self.assertEqual(report["rows"], 990)
        self.assertFalse(report["sales_history_available"])
        self.assertEqual(report["missing_by_column"]["category"], 1)

    def test_dataset_import_preflight_is_read_only_and_reports_anomalies(self):
        rows, warnings = prepare(settings.dataset_path)
        self.assertEqual(len(rows), 990)
        self.assertEqual(warnings["missing_categories"], 1)
        self.assertEqual(warnings["received_after_last_order"], 475)
        self.assertNotIn("category_id", rows[0])

    def test_time_split_is_chronological_and_uses_train_only_mean(self):
        origin = date(2026, 1, 1)
        observations = [(origin + timedelta(days=i), float(i)) for i in range(20)]
        result = evaluate_naive_time_baseline(observations)
        self.assertEqual(result["split"], "chronological")
        self.assertLess(result["train_end"], result["test_start"])
        self.assertEqual(result["next_prediction"], 7.5)
        self.assertEqual(result["test_count"], 4)

    def test_rejects_insufficient_history_instead_of_fabricating_metrics(self):
        with self.assertRaises(InsufficientSalesHistory):
            evaluate_naive_time_baseline([(date(2026, 1, 1), 10.0)])


if __name__ == "__main__":
    unittest.main()
