"""Security tests for JWT-scoped and privileged Supabase access."""

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.routes.core import request_repository
from app.core.security import CurrentUser, authenticate_user
from app.repositories.grocery import GroceryRepository
from app.schemas.core import Role
from app.services import supabase_client
from app.tools import business_tools


class SupabaseClientSeparationTests(unittest.TestCase):
    def test_user_client_uses_publishable_key_and_forwards_exact_jwt(self):
        fake_client = MagicMock()
        token = "test-user-jwt-value"
        with patch.object(supabase_client, "create_client", return_value=fake_client) as create:
            returned = supabase_client.create_user_client(token)

        self.assertIs(returned, fake_client)
        create.assert_called_once_with(
            supabase_client.settings.supabase_url.strip(),
            supabase_client.settings.supabase_publishable_key.get_secret_value().strip(),
        )
        fake_client.postgrest.auth.assert_called_once_with(token)
        self.assertNotIn(token, repr(supabase_client.service_client.postgrest.headers))

    def test_real_sdk_builds_postgrest_request_with_user_bearer(self):
        token = "request-scoped-test-jwt"
        scoped_client = supabase_client.create_user_client(token)
        try:
            request = scoped_client.table("profiles").select("id").request
            self.assertEqual(request.headers.get("Authorization"), f"Bearer {token}")
        finally:
            supabase_client.close_user_client(scoped_client)

    def test_missing_and_invalid_tokens_are_rejected_without_leaking_token(self):
        with self.assertRaises(HTTPException) as missing:
            authenticate_user(None)
        self.assertEqual(missing.exception.status_code, 401)

        token = "invalid-test-token"
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        with patch.object(supabase_client.service_client.auth, "get_user", side_effect=ValueError("invalid")):
            with self.assertRaises(HTTPException) as invalid:
                authenticate_user(credentials)
        self.assertEqual(invalid.exception.status_code, 401)
        self.assertNotIn(token, invalid.exception.detail)

    def test_authenticated_user_gets_request_client_and_scoped_profile_lookup(self):
        token = "authenticated-test-jwt"
        auth_user = SimpleNamespace(id="profile-123", email="staff@example.test")
        auth_response = SimpleNamespace(user=auth_user)
        scoped_client = MagicMock()
        (
            scoped_client.table.return_value.select.return_value.eq.return_value
            .single.return_value.execute.return_value.data
        ) = {"role": "staff", "display_name": "Staff"}
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

        with patch.object(supabase_client.service_client.auth, "get_user", return_value=auth_response) as verify:
            with patch("app.core.security.create_user_client", return_value=scoped_client) as create_scoped:
                    current = authenticate_user(credentials)

        verify.assert_called_once_with(token)
        create_scoped.assert_called_once_with(token)
        scoped_client.table.assert_called_once_with("profiles")
        scoped_client.table.return_value.select.assert_called_once_with("role, display_name")
        scoped_client.table.return_value.select.return_value.eq.assert_called_once_with("id", "profile-123")
        self.assertEqual(current.role, Role.STAFF)
        self.assertIs(current.db_client, scoped_client)
        self.assertNotIn(token, repr(current))


class RepositoryAuthorizationTests(unittest.TestCase):
    def test_reads_are_user_scoped_and_privileged_write_requires_explicit_client(self):
        user_client = MagicMock()
        service = MagicMock()
        repo = GroceryRepository(user_client)
        with self.assertRaises(RuntimeError):
            repo.set_profile_role("profile-2", "manager")

        authorized_repo = GroceryRepository(user_client, privileged_client=service)
        authorized_repo.set_profile_role("profile-2", "manager")
        service.table.assert_called_once_with("profiles")

    def test_staff_cannot_construct_privileged_repo_for_manager_or_admin_work(self):
        staff = CurrentUser(id="staff-1", email=None, role=Role.STAFF, db_client=MagicMock())
        with self.assertRaises(HTTPException) as error:
            request_repository(staff, privileged_roles=(Role.ADMIN, Role.MANAGER))
        self.assertEqual(error.exception.status_code, 403)

    def test_manager_can_construct_privileged_repo_only_for_manager_work(self):
        manager = CurrentUser(id="manager-1", email=None, role=Role.MANAGER, db_client=MagicMock())
        repo = request_repository(manager, privileged_roles=(Role.ADMIN, Role.MANAGER))
        self.assertIs(repo.user_client, manager.db_client)
        self.assertIs(repo.privileged_client, supabase_client.service_client)

    def test_manager_cannot_construct_admin_only_repository(self):
        manager = CurrentUser(id="manager-1", email=None, role=Role.MANAGER, db_client=MagicMock())
        with self.assertRaises(HTTPException) as error:
            request_repository(manager, privileged_roles=(Role.ADMIN,))
        self.assertEqual(error.exception.status_code, 403)

    def test_admin_can_construct_admin_authorized_repository(self):
        admin = CurrentUser(id="admin-1", email=None, role=Role.ADMIN, db_client=MagicMock())
        repo = request_repository(admin, privileged_roles=(Role.ADMIN,))
        self.assertIs(repo.privileged_client, supabase_client.service_client)

    def test_staff_cannot_invoke_manager_only_business_tool(self):
        staff = CurrentUser(id="staff-1", email=None, role=Role.STAFF, db_client=MagicMock())
        with patch.object(business_tools.replenishment, "create_purchase_order") as create_order:
            with self.assertRaises(PermissionError):
                business_tools.purchase_order_creation_tool(staff, "recommendation-1")
        create_order.assert_not_called()

    def test_read_repository_has_no_privileged_client(self):
        staff = CurrentUser(id="staff-1", email=None, role=Role.STAFF, db_client=MagicMock())
        repo = request_repository(staff)
        self.assertIs(repo.user_client, staff.db_client)
        self.assertIsNone(repo.privileged_client)


_LIVE_USER_JWT = os.getenv("SUPABASE_RLS_TEST_USER_JWT")
_LIVE_USER_ID = os.getenv("SUPABASE_RLS_TEST_USER_ID")
_LIVE_OTHER_PROFILE_ID = os.getenv("SUPABASE_RLS_TEST_OTHER_PROFILE_ID")


@unittest.skipUnless(
    _LIVE_USER_JWT and _LIVE_USER_ID and _LIVE_OTHER_PROFILE_ID,
    "Set SUPABASE_RLS_TEST_USER_JWT, SUPABASE_RLS_TEST_USER_ID, and "
    "SUPABASE_RLS_TEST_OTHER_PROFILE_ID for live read-only RLS verification",
)
class LiveSupabaseRlsTests(unittest.TestCase):
    def test_non_admin_user_can_read_self_but_not_another_existing_profile(self):
        from app.services.supabase_client import service_client

        user_client = supabase_client.create_user_client(_LIVE_USER_JWT)
        own_profile = (
            user_client.table("profiles").select("id, role")
            .eq("id", _LIVE_USER_ID).limit(1).execute().data
        )
        other_profile_privileged = (
            service_client.table("profiles").select("id")
            .eq("id", _LIVE_OTHER_PROFILE_ID).limit(1).execute().data
        )
        self.assertTrue(own_profile, "Configured user profile was not readable")
        self.assertTrue(other_profile_privileged, "Configured comparison profile must exist")
        if own_profile[0]["role"] == Role.ADMIN.value:
            self.skipTest("RLS isolation test requires a non-admin user")

        other_profile_user_scoped = (
            user_client.table("profiles").select("id")
            .eq("id", _LIVE_OTHER_PROFILE_ID).limit(1).execute().data
        )
        self.assertEqual(other_profile_user_scoped, [])


if __name__ == "__main__":
    unittest.main()
