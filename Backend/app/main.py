"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.routes import router as api_router

app = FastAPI(
    title="GroceryBrain API",
    description="Backend API for GroceryBrain inventory and sales management.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/", tags=["service"])
async def root() -> dict[str, str]:
    """Return basic service information."""
    return {"name": app.title, "environment": settings.app_env}


@app.get("/health", tags=["service"])
async def health() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}


# Routers can be included here as the API grows.
