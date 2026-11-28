"""CrewAI LLM adapter built from the existing Cohere settings."""

from crewai import LLM

from app.core.config import settings


def create_crewai_llm() -> LLM:
    """Configure LiteLLM's Cohere Chat adapter without making a model request."""
    api_key = settings.cohere_api_key.get_secret_value().strip()
    model = settings.cohere_model.strip()
    if not api_key or not model:
        raise RuntimeError("COHERE_API_KEY and COHERE_MODEL are required for CrewAI")

    model_name = model if model.startswith("cohere_chat/") else f"cohere_chat/{model}"
    try:
        return LLM(
            model=model_name,
            api_key=api_key,
            temperature=0,
            timeout=25,
            max_tokens=4096,
            additional_params={"num_retries": 0},
        )
    except Exception as exc:
        raise RuntimeError("Unable to initialize the CrewAI Cohere LLM adapter") from exc
