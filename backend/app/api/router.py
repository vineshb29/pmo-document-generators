# backend/app/api/router.py

from fastapi import APIRouter

from app.api.v1 import (
    health,
    sow,
    ifa_sow,
    engagement_letters,
    dashboard,
    simple_proposals,
)


api_router = APIRouter()

# Core routes
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(sow.router, prefix="/sow", tags=["sow"])
api_router.include_router(ifa_sow.router, prefix="/ifa-sow", tags=["ifa-sow"])
api_router.include_router(engagement_letters.router, prefix="/engagement-letter", tags=["engagement-letter"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(simple_proposals.router, prefix="/simple-proposals", tags=["simple-proposals"])

