"""Platform endpoint and persistence contracts. External Supabase is mocked."""

from datetime import date, datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException

from app.api.routes import core, platform
from app.core.security import CurrentUser, get_current_user
from app.repositories.grocery import GroceryRepository
from app.schemas.core import Role
from app.schemas.crew import GroceryCrewRequest
from app.schemas.platform import StoreSettings
from app.services.workflow_runs import DatabaseWorkflowRunStore
from app.services.replenishment import calculate_reorder


class ForecastSemanticsTests(unittest.TestCase):
    def test_get_forecast_calculates_without_persisting(self):
        user = CurrentUser("u1", None, Role.STAFF, db_client=object())
        value = {"product_id": "p1", "predicted_demand": 5, "horizon": "daily", "model_name": "baseline", "metrics": {}}
        with patch.object(core, "_calculate_forecast", return_value=(value, {"model": "baseline"})), \
             patch.object(GroceryRepository, "save_forecast") as save:
            response = core.predict_demand("SKU1", user)
        self.assertFalse(response["persisted"])
        self.assertEqual(response["forecast"], value)
        save.assert_not_called()

    def test_post_forecast_is_the_explicit_persist_operation(self):
        user = CurrentUser("u1", None, Role.STAFF, db_client=object())
        value = {"product_id": "p1", "predicted_demand": 5, "horizon": "daily", "model_name": "baseline", "metrics": {}}
        repo = MagicMock()
        repo.save_forecast.return_value = {"id": "forecast-1", **value}
        with patch.object(core, "_calculate_forecast", return_value=(value, {"model": "baseline"})), \
             patch.object(core, "request_repository", return_value=repo):
            response = core.create_forecast("SKU1", user)
        self.assertTrue(response["persisted"])
        repo.save_forecast.assert_called_once()


class PlatformContractTests(unittest.TestCase):
    def test_openapi_registers_expected_stage2_endpoints(self):
        from app.main import app

        paths = app.openapi()["paths"]
        for path, method in (
            ("/api/v1/dashboard/metrics", "get"),
            ("/api/v1/sales/transactions", "get"),
            ("/api/v1/sales/analytics", "get"),
            ("/api/v1/audit-events", "get"),
            ("/api/v1/notifications", "get"),
            ("/api/v1/notifications/{notification_id}/read", "patch"),
            ("/api/v1/settings", "get"),
            ("/api/v1/settings", "patch"),
            ("/api/v1/agents/replenishment-workflows", "get"),
            ("/api/v1/agents/replenishment-workflows/{workflow_id}/tasks", "get"),
            ("/api/v1/forecasts/{product_id}", "get"),
            ("/api/v1/forecasts/{product_id}", "post"),
        ):
            self.assertIn(method, paths[path])
            self.assertTrue(paths[path][method].get("security"), f"{method} {path} must require auth")
        self.assertNotIn("/api/v1/assistant", paths)

    def test_date_range_is_utc_and_end_date_is_inclusive(self):
        start, end = platform._range(date(2026, 1, 1), date(2026, 1, 2))
        self.assertEqual(start, datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(end, datetime(2026, 1, 2, 23, 59, 59, 999999, tzinfo=timezone.utc))
        with self.assertRaises(HTTPException):
            platform._range(date(2026, 1, 3), date(2026, 1, 2))

    def test_settings_reject_invalid_values(self):
        with self.assertRaises(ValueError):
            StoreSettings(critical_stock_threshold=-1)
        with self.assertRaises(ValueError):
            StoreSettings(currency_code="USDollars")
        with self.assertRaises(ValueError):
            StoreSettings(timezone_name="Not/A_Timezone")

    def test_analytics_repository_calls_user_scoped_rpc_only(self):
        client = MagicMock()
        client.rpc.return_value.execute.return_value.data = {"transactions": 4}
        repo = GroceryRepository(client)
        result = repo.sales_analytics(start=None, end=None)
        self.assertEqual(result, {"transactions": 4})
        client.rpc.assert_called_once_with("grocerybrain_sales_analytics", {"p_start": None, "p_end": None})
        client.table.assert_not_called()

    def test_platform_routes_remain_authenticated_and_settings_write_role_limited(self):
        from fastapi.testclient import TestClient
        from app.main import app

        staff = CurrentUser("staff-1", None, Role.STAFF, db_client=object())
        app.dependency_overrides[get_current_user] = lambda: staff
        try:
            with patch("app.services.workflow_runs.DatabaseWorkflowRunStore.recover_interrupted"):
                response = TestClient(app).patch("/api/v1/settings", json={"store_name": "One Store"})
        finally:
            app.dependency_overrides.clear()
        self.assertEqual(response.status_code, 403)


class MigrationSafetyTests(unittest.TestCase):
    def test_migration_defines_owner_rls_and_invoker_analytics(self):
        migration = Path(__file__).parents[1] / "supabase" / "migrations" / "202611280002_phase5_stage2_platform.sql"
        sql = migration.read_text(encoding="utf-8").lower()
        for expected in (
            "alter table public.agent_workflows enable row level security",
            "user_id = (select auth.uid())",
            "security invoker",
            "create table if not exists public.audit_events",
            "create table if not exists public.notifications",
            "create table if not exists public.store_settings",
            "coalesce(c.name,'uncategorized')",
            "grant update(read_at) on public.notifications to authenticated",
            "grant select on public.agent_workflows, public.agent_workflow_tasks to authenticated",
            "status in ('queued','running','succeeded','blocked','failed','interrupted')",
            "prior sequential workflow task is incomplete",
        ):
            self.assertIn(expected, sql)

    def test_workflow_writes_are_server_only_and_analytics_are_not_public(self):
        migration = Path(__file__).parents[1] / "supabase" / "migrations" / "202611280002_phase5_stage2_platform.sql"
        sql = migration.read_text(encoding="utf-8").lower()
        self.assertIn("revoke all on function public.grocerybrain_sales_analytics", sql)
        self.assertIn("create policy agent_workflows_owner_select", sql)
        self.assertNotIn("create policy agent_workflows_owner_update", sql)
        self.assertNotIn("create policy workflow_tasks_owner_access", sql)


class WorkflowPersistenceTests(unittest.TestCase):
    def test_start_persists_owner_request_and_six_queued_tasks_server_side(self):
        run_id = "4be64852-89a2-4b10-93ca-51ddab98fb91"
        row = {"id": run_id, "status": "queued", "workflow_type": "replenishment",
               "created_at": "2026-11-28T12:00:00+00:00", "updated_at": "2026-11-28T12:00:00+00:00"}
        service_client = MagicMock()
        service_client.table.return_value.insert.return_value.execute.return_value.data = [row]
        with patch("app.services.workflow_runs.service_client", service_client):
            result = DatabaseWorkflowRunStore().create("user-1", MagicMock(),
                GroceryCrewRequest(product_ids=["SKU-1"]))
        self.assertEqual(str(result.workflow_id), run_id)
        self.assertEqual(result.status, "queued")
        self.assertEqual(service_client.table.call_args_list[0].args[0], "agent_workflows")
        self.assertEqual(service_client.table.call_args_list[1].args[0], "agent_workflow_tasks")
        task_rows = service_client.table.return_value.insert.call_args.args[0]
        self.assertEqual(len(task_rows), 6)
        self.assertTrue(all(task["status"] == "queued" for task in task_rows))

    def test_restart_recovery_marks_unfinished_runs_without_replay(self):
        service_client = MagicMock()
        with patch("app.services.workflow_runs.service_client", service_client):
            DatabaseWorkflowRunStore().recover_interrupted()
        updates = [call.args[0] for call in service_client.table.return_value.update.call_args_list]
        self.assertIn("interrupted", str(updates[0]))
        self.assertIn("Not resumed after backend restart", str(updates[-1]))

    def test_status_read_filters_by_initiating_user(self):
        user_client = MagicMock()
        user_client.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = None
        user = CurrentUser("owner-1", None, Role.STAFF, db_client=user_client)
        found = DatabaseWorkflowRunStore().get(uuid4(), user.id, user)
        self.assertIsNone(found)
        calls = user_client.table.return_value.select.return_value.eq.call_args_list
        self.assertEqual(calls[0].args, ("id", unittest.mock.ANY))

    def test_admin_cross_owner_access_depends_on_explicit_admin_role(self):
        admin_client = MagicMock()
        admin_client.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = None
        admin = CurrentUser("admin-1", None, Role.ADMIN, db_client=admin_client)
        self.assertIsNone(DatabaseWorkflowRunStore().get(uuid4(), "different-owner", admin))
        calls = admin_client.table.return_value.select.return_value.eq.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["id"])


class PersistedSettingsBusinessLogicTests(unittest.TestCase):
    def test_store_order_constraints_feed_deterministic_reorder_calculation(self):
        product = {"product_id": "SKU1", "stock_quantity": 0, "reorder_level": 4,
                   "reorder_quantity": 2, "unit_price": 3, "status": "Active"}
        result = calculate_reorder(product, safety_stock=0, minimum_order_quantity=10,
                                   approval_cost_threshold=25)
        self.assertEqual(result["recommended_quantity"], 10)
        self.assertEqual(result["estimated_cost"], 30)
        self.assertTrue(result["requires_approval"])
        self.assertTrue(any("review threshold" in reason for reason in result["reasoning"]))


if __name__ == "__main__":
    unittest.main()
