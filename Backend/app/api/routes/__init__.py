"""Versioned API routes."""

from fastapi import APIRouter

from app.api.routes.agent_workflows import router as agent_workflows_router
from app.api.routes.core import router as core_router
from app.api.routes.platform import router as platform_router

router = APIRouter()
router.include_router(core_router)
router.include_router(agent_workflows_router)
router.include_router(platform_router)
