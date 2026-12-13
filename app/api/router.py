from fastapi import APIRouter

from app.api import analytics, candles, instruments

router = APIRouter(prefix="/api/v1")
router.include_router(instruments.router)
router.include_router(candles.router)
router.include_router(analytics.router)
