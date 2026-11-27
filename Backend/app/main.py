"""FastAPI application entry point."""

from fastapi import FastAPI

from app.core.config import settings

app = FastAPI(
    title="GroceryBrain API",
    description="Backend API for GroceryBrain inventory and sales management.",
    version="0.1.0",
)


@app.get("/", tags=["service"])
async def root() -> dict[str, str]:
    """Return basic service information."""
    return {"name": app.title, "environment": settings.app_env}


@app.get("/health", tags=["service"])
async def health() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}


# Routers can be included here as the API grows.
