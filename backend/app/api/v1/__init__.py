"""API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import (
    buyers,
    commodities,
    config,
    dashboard,
    metrics,
    orders,
    pincodes,
    quotes,
    sell_events,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(commodities.router)
api_v1_router.include_router(pincodes.router)
api_v1_router.include_router(buyers.router)
api_v1_router.include_router(sell_events.router)
api_v1_router.include_router(quotes.router)
api_v1_router.include_router(orders.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(config.router)
api_v1_router.include_router(metrics.router)
