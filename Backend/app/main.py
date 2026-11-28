"""FastAPI application entry point."""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.routes import router as api_router
from app.services.workflow_runs import DatabaseWorkflowRunStore

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Do not replay a CrewAI run after process restart: prior tasks may have
    # performed non-idempotent work in future versions. Persist interruption.
    try:
        if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("UNITTEST_CURRENT_TEST"):
            yield
            return
        DatabaseWorkflowRunStore().recover_interrupted()
    except Exception:
        # A missing/unapplied Phase 5 migration is reported without logging DB
        # response bodies or credentials. Health still reports process liveness.
        logger.error("Workflow recovery could not inspect durable workflow tables")
    yield

app = FastAPI(
    title="GroceryBrain API",
    description="Backend API for GroceryBrain inventory and sales management.",
    version="0.1.0",
    lifespan=lifespan,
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
