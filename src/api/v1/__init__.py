"""API v1 — compose product routers here."""

from fastapi import APIRouter

from src.api.v1.programme_routes import router as programme_router
from src.api.v1.work_item_routes import router as work_item_router

api_router = APIRouter()
api_router.include_router(programme_router)
api_router.include_router(work_item_router)

# Example:
# from src.api.v1.example_routes import router as example_router
# api_router.include_router(example_router, prefix="/example", tags=["Example"])
