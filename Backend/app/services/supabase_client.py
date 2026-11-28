"""Privileged and user-scoped Supabase clients.

The service client is for trusted backend operations only. Authenticated request
clients use the publishable key and forward the user's JWT to PostgREST so RLS
policies evaluate the actual user identity.
"""

from supabase import Client, create_client

from app.core.config import settings


def _create_client(key: str) -> Client:
    try:
        url = settings.supabase_url.strip()
        if not url or not key:
            raise ValueError("Supabase URL and API key must not be blank")
        return create_client(url, key)
    except Exception as exc:
        raise RuntimeError("Unable to initialize a Supabase client") from exc


def create_service_client() -> Client:
    """Create the server-only service-role client."""
    return _create_client(settings.supabase_key.get_secret_value().strip())


def create_user_client(access_token: str) -> Client:
    """Create a fresh publishable-key client carrying this user's JWT."""
    token = access_token.strip()
    if not token:
        raise ValueError("A non-empty user access token is required")
    scoped_client = _create_client(settings.supabase_publishable_key.get_secret_value().strip())
    # PostgREST uses this Authorization bearer token to assume the authenticated
    # role and apply RLS. Keep this client request-local; never mutate the shared
    # service client or another user's client.
    scoped_client.postgrest.auth(token)
    return scoped_client


def close_user_client(scoped_client: Client) -> None:
    """Close the request-scoped SDK HTTP sessions after a response completes."""
    try:
        scoped_client.auth.close()
    except Exception:
        pass
    postgrest = getattr(scoped_client, "_postgrest", None)
    if postgrest is not None:
        try:
            postgrest.session.close()
        except Exception:
            pass


service_client = create_service_client()
