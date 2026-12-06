"""Async Redis cache helper with graceful fallback and event-loop safety."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger("cropxchange.cache")


class RedisCache:
    """Manages an async Redis client bound cleanly to the running event loop."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url or settings.REDIS_URL
        self._client: aioredis.Redis | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _get_client(self) -> aioredis.Redis:
        loop = asyncio.get_running_loop()
        if self._client is None or self._loop is not loop:
            self._client = aioredis.from_url(
                self._url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0,
            )
            self._loop = loop
        return self._client

    async def get_json(self, key: str) -> Any | None:
        """Fetch and deserialize a JSON value from Redis, returning None on miss/error."""
        try:
            client = self._get_client()
            raw = await client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except (RedisError, OSError, ValueError) as exc:
            logger.debug("Redis GET failed for key=%s: %s", key, exc)
            return None

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> bool:
        """Serialize value as JSON and store in Redis with TTL."""
        try:
            client = self._get_client()
            await client.set(key, json.dumps(value, default=str), ex=ttl_seconds)
            return True
        except (RedisError, OSError, TypeError) as exc:
            logger.debug("Redis SET failed for key=%s: %s", key, exc)
            return False

    async def delete(self, *keys: str) -> int:
        """Delete one or more keys from Redis."""
        if not keys:
            return 0
        try:
            client = self._get_client()
            return int(await client.delete(*keys))
        except (RedisError, OSError) as exc:
            logger.debug("Redis DELETE failed for keys=%s: %s", keys, exc)
            return 0

    def client(self) -> aioredis.Redis:
        """Return an event-loop-bound Redis client for direct atomic commands."""
        return self._get_client()

    async def close(self) -> None:
        """Close the underlying Redis connection pool if running on current loop."""
        client = self._client
        loop = self._loop
        self._client = None
        self._loop = None
        if client is None:
            return
        try:
            if loop is asyncio.get_running_loop():
                await client.aclose()
        except Exception:
            pass


redis_cache = RedisCache()
