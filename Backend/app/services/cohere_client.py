"""Reusable Cohere SDK client; importing this module sends no requests."""

import cohere

from app.core.config import settings


def create_cohere_client() -> cohere.Client:
    """Construct the configured Cohere client without calling the API."""
    try:
        api_key = settings.cohere_api_key.get_secret_value().strip()
        if not api_key:
            raise ValueError("COHERE_API_KEY must not be blank")
        return cohere.ClientV2(api_key=api_key)
    except Exception as exc:
        raise RuntimeError("Unable to initialize the Cohere client") from exc


client = create_cohere_client()
