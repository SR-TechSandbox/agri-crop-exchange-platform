"""Redpanda / Kafka-compatible async event bus using aiokafka."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from aiokafka import AIOKafkaProducer
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.errors import KafkaError, TopicAlreadyExistsError

from app.core.config import settings

logger = logging.getLogger("cropxchange.events")

TOPIC_SELL_PUBLISHED = "sell.published"
TOPIC_SELL_CHILD_CREATED = "sell.child_created"
TOPIC_QUOTE_SUBMITTED = "quote.submitted"
TOPIC_ORDER_ACCEPTED = "order.accepted"
TOPIC_ORDER_CANCELLED = "order.cancelled"
TOPIC_LOT_EXPIRED = "lot.expired"

ALL_TOPICS: tuple[str, ...] = (
    TOPIC_SELL_PUBLISHED,
    TOPIC_SELL_CHILD_CREATED,
    TOPIC_QUOTE_SUBMITTED,
    TOPIC_ORDER_ACCEPTED,
    TOPIC_ORDER_CANCELLED,
    TOPIC_LOT_EXPIRED,
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def build_event_envelope(
    event_type: str,
    root_event_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Construct the standardized CropXchange event envelope."""
    return {
        "event_type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "root_event_id": root_event_id,
        "payload": payload,
    }


async def ensure_topics_exist(
    bootstrap_servers: str | None = None,
    topics: tuple[str, ...] = ALL_TOPICS,
) -> bool:
    """Create Redpanda topics if they do not already exist."""
    servers = bootstrap_servers or settings.KAFKA_BOOTSTRAP_SERVERS
    admin = AIOKafkaAdminClient(
        bootstrap_servers=servers,
        request_timeout_ms=3000,
    )
    try:
        await admin.start()
        new_topics = [
            NewTopic(name=topic, num_partitions=1, replication_factor=1)
            for topic in topics
        ]
        try:
            await admin.create_topics(new_topics=new_topics, validate_only=False)
        except TopicAlreadyExistsError:
            pass
        except Exception as exc:
            # Redpanda may return per-topic TopicAlreadyExistsError inside a batch
            if "TopicAlreadyExistsError" not in repr(exc):
                raise
        return True
    except Exception as exc:
        logger.warning(
            "Unable to ensure Redpanda topics on %s: %s", servers, exc
        )
        return False
    finally:
        try:
            await admin.close()
        except Exception:
            pass


class EventBus:
    """Manages an async Kafka producer bound to the active event loop."""

    def __init__(self, bootstrap_servers: str | None = None) -> None:
        self._bootstrap_servers = bootstrap_servers or settings.KAFKA_BOOTSTRAP_SERVERS
        self._producer: AIOKafkaProducer | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._topics_checked = False

    async def start(self) -> None:
        """Start the persistent producer and ensure topics exist."""
        loop = asyncio.get_running_loop()
        if self._producer is not None and self._loop is loop:
            return
        if self._producer is not None:
            await self.stop()

        if not self._topics_checked:
            await ensure_topics_exist(self._bootstrap_servers)
            self._topics_checked = True

        producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap_servers,
            value_serializer=lambda v: json.dumps(v, default=_json_default).encode(
                "utf-8"
            ),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
            request_timeout_ms=3000,
            max_batch_size=16384,
        )
        await producer.start()
        self._producer = producer
        self._loop = loop

    async def stop(self) -> None:
        """Flush and stop the producer if running on the current loop."""
        producer = self._producer
        loop = self._loop
        self._producer = None
        self._loop = None
        if producer is None:
            return
        try:
            if loop is asyncio.get_running_loop():
                await producer.stop()
        except Exception as exc:
            logger.debug("Error stopping Kafka producer: %s", exc)

    async def publish(
        self,
        topic: str,
        root_event_id: str,
        payload: dict[str, Any],
    ) -> bool:
        """Publish an event envelope after DB commit; never raises on broker errors."""
        envelope = build_event_envelope(topic, root_event_id, payload)
        try:
            loop = asyncio.get_running_loop()
            if self._producer is None or self._loop is not loop:
                await self.start()
            assert self._producer is not None
            await self._producer.send_and_wait(
                topic,
                value=envelope,
                key=root_event_id,
            )
            return True
        except (KafkaError, OSError, TimeoutError, Exception) as exc:
            logger.warning(
                "Redpanda publish skipped/failed for topic=%s root_event_id=%s: %s",
                topic,
                root_event_id,
                exc,
            )
            # Reset stale producer if loop/connection broke
            self._producer = None
            self._loop = None
            return False


event_bus = EventBus()


async def publish_event(
    topic: str,
    root_event_id: str,
    payload: dict[str, Any],
) -> bool:
    """Convenience wrapper around the module-level EventBus."""
    return await event_bus.publish(topic, root_event_id, payload)
