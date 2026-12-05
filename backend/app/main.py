"""CropXchange FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_v1_router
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": settings.APP_NAME}


app.include_router(api_v1_router)
