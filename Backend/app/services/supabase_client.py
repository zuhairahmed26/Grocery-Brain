"""Reusable Supabase SDK client; initialization does not alter the database."""

from supabase import Client, create_client

from app.core.config import settings


def create_supabase_client() -> Client:
    """Construct the configured Supabase client without database operations."""
    try:
        url = settings.supabase_url.strip()
        key = settings.supabase_key.get_secret_value().strip()
        if not url or not key:
            raise ValueError("SUPABASE_URL and SUPABASE_KEY must not be blank")
        return create_client(url, key)
    except Exception as exc:
        raise RuntimeError("Unable to initialize the Supabase client") from exc


client = create_supabase_client()
