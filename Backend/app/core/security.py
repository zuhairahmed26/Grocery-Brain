from __future__ import annotations

"""Supabase Auth token verification and application role checks."""

from dataclasses import dataclass, field
from typing import Annotated, Iterator, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from supabase import Client

from app.services.supabase_client import close_user_client, create_user_client, service_client
from app.schemas.core import Role

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: Optional[str]
    role: Role
    db_client: Optional[Client] = field(default=None, repr=False, compare=False)
    access_token: Optional[str] = field(default=None, repr=False, compare=False)
    display_name: Optional[str] = None


def authenticate_user(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer)],
) -> CurrentUser:
    """Ask Supabase Auth to verify the supplied access token, then load its role."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bearer access token required")
    user_client = None
    try:
        response = service_client.auth.get_user(credentials.credentials)
        auth_user = response.user
        if auth_user is None:
            raise ValueError("No authenticated user returned")
        user_client = create_user_client(credentials.credentials)
        profile = (
            user_client.table("profiles")
            .select("role, display_name")
            .eq("id", str(auth_user.id))
            .single()
            .execute()
            .data
        )
        role = Role(profile["role"])
    except Exception as exc:
        # Do not leak upstream error detail or token contents.
        if user_client is not None:
            close_user_client(user_client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or inactive access token") from exc
    return CurrentUser(
        id=str(auth_user.id), email=auth_user.email, role=role,
        db_client=user_client, access_token=credentials.credentials,
        display_name=profile.get("display_name"),
    )


def get_current_user(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer)],
) -> Iterator[CurrentUser]:
    """Yield an authenticated request context and close its HTTP sessions."""
    user = authenticate_user(credentials)
    try:
        yield user
    finally:
        if user.db_client is not None:
            close_user_client(user.db_client)


def require_roles(*allowed: Role):
    def dependency(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role for this operation")
        return user

    return dependency


AuthenticatedUser = Annotated[CurrentUser, Depends(get_current_user)]
AdminUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN))]
ManagerUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN, Role.MANAGER))]
InventoryUser = Annotated[CurrentUser, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.STAFF))]
