"""Versioned API routes."""

from fastapi import APIRouter

from app.api.routes.core import router as core_router

router = APIRouter()
router.include_router(core_router)
