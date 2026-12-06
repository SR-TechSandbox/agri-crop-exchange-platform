"""Lightweight zero-PII portal traffic metrics backed by Redis with in-memory fallback."""

from __future__ import annotations

import asyncio
import hashlib
import logging

from fastapi import APIRouter, Request
from pydantic import BaseModel
from redis.exceptions import RedisError

from app.core.cache import redis_cache
from app.core.config import settings

logger = logging.getLogger("cropxchange.metrics")

router = APIRouter(prefix="/metrics", tags=["metrics"])

REDIS_KEY_PAGE_HITS = "cropxchange:metrics:page_hits"
REDIS_KEY_REQUESTS_SERVED = "cropxchange:metrics:requests_served"
REDIS_KEY_UNIQUE_VISITORS = "cropxchange:metrics:unique_visitors"
_VISITOR_SALT = settings.METRICS_SALT

# In-memory fallback when Redis is temporarily unavailable
_fallback_lock = asyncio.Lock()
_mem_page_hits = 0
_mem_requests_served = 0
_mem_unique_visitors: set[str] = set()


class PortalMetricsOut(BaseModel):
    page_hits: int
    requests_served: int
    unique_visitors: int


def _compute_visitor_hash(request: Request) -> str:
    """Compute a non-reversible SHA-256 hash of client IP + User-Agent + salt."""
    forwarded = request.headers.get("x-forwarded-for", "")
    client_ip = (
        forwarded.split(",")[0].strip()
        if forwarded
        else (request.client.host if request.client else "unknown")
    )
    user_agent = request.headers.get("user-agent", "unknown")
    raw = f"{client_ip}|{user_agent}|{_VISITOR_SALT}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def increment_requests_served() -> None:
    """Increment total served /api/v1/* request counter in Redis or fallback memory."""
    global _mem_requests_served
    try:
        client = redis_cache.client()
        await client.incr(REDIS_KEY_REQUESTS_SERVED)
    except (RedisError, OSError) as exc:
        logger.debug("Metrics Redis INCR requests_served failed, using fallback: %s", exc)
        async with _fallback_lock:
            _mem_requests_served += 1


async def record_visit(visitor_hash: str) -> PortalMetricsOut:
    """Record a frontend page hit and unique visitor hash, then return all counters."""
    global _mem_page_hits
    try:
        client = redis_cache.client()
        pipe = client.pipeline()
        pipe.incr(REDIS_KEY_PAGE_HITS)
        pipe.pfadd(REDIS_KEY_UNIQUE_VISITORS, visitor_hash)
        pipe.get(REDIS_KEY_REQUESTS_SERVED)
        pipe.pfcount(REDIS_KEY_UNIQUE_VISITORS)
        hits, _, reqs_raw, unique_cnt = await pipe.execute()
        return PortalMetricsOut(
            page_hits=int(hits or 0),
            requests_served=int(reqs_raw or 0),
            unique_visitors=int(unique_cnt or 0),
        )
    except (RedisError, OSError) as exc:
        logger.debug("Metrics Redis visit failed, using fallback: %s", exc)
        async with _fallback_lock:
            _mem_page_hits += 1
            _mem_unique_visitors.add(visitor_hash)
            return PortalMetricsOut(
                page_hits=_mem_page_hits,
                requests_served=_mem_requests_served,
                unique_visitors=len(_mem_unique_visitors),
            )


async def fetch_metrics() -> PortalMetricsOut:
    """Read current portal traffic counters from Redis or fallback memory."""
    try:
        client = redis_cache.client()
        pipe = client.pipeline()
        pipe.get(REDIS_KEY_PAGE_HITS)
        pipe.get(REDIS_KEY_REQUESTS_SERVED)
        pipe.pfcount(REDIS_KEY_UNIQUE_VISITORS)
        hits_raw, reqs_raw, unique_cnt = await pipe.execute()
        return PortalMetricsOut(
            page_hits=int(hits_raw or 0),
            requests_served=int(reqs_raw or 0),
            unique_visitors=int(unique_cnt or 0),
        )
    except (RedisError, OSError) as exc:
        logger.debug("Metrics Redis read failed, using fallback: %s", exc)
        async with _fallback_lock:
            return PortalMetricsOut(
                page_hits=_mem_page_hits,
                requests_served=_mem_requests_served,
                unique_visitors=len(_mem_unique_visitors),
            )


@router.post("/visit", response_model=PortalMetricsOut)
async def register_portal_visit(request: Request) -> PortalMetricsOut:
    """Record a frontend page load hit and privacy-safe unique visitor hash."""
    visitor_hash = _compute_visitor_hash(request)
    return await record_visit(visitor_hash)


@router.get("", response_model=PortalMetricsOut)
async def get_portal_metrics() -> PortalMetricsOut:
    """Return current portal traffic counters."""
    return await fetch_metrics()
