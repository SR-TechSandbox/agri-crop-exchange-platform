"""CropXchange FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_v1_router
from app.api.v1.metrics import increment_requests_served
from app.core.cache import redis_cache
from app.core.config import settings
from app.core.events import event_bus


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Ensure Redpanda producer starts and flushes cleanly with the server."""
    try:
        await event_bus.start()
    except Exception:
        pass
    try:
        yield
    finally:
        await event_bus.stop()
        await redis_cache.close()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.3.0",
    description="Agriculture Crops Exchange Platform — Reverse-ONDC Discovery & Simulator API",
    lifespan=lifespan,
)


@app.middleware("http")
async def track_api_requests_middleware(request: Request, call_next):
    """Increment requests_served counter for all /api/v1/* calls except /api/v1/metrics."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/v1/") and not path.startswith("/api/v1/metrics"):
        try:
            await increment_requests_served()
        except Exception:
            pass
    return response


_default_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_extra_origins = [
    origin.strip()
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*_default_origins, *_extra_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": settings.APP_NAME}


app.include_router(api_v1_router)
