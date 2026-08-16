"""`RedisIncidentEventPublisher` — the only concrete `IncidentEventPublisher`
(domain/ports.py). Publishes to the `incidents.updates` Redis pub/sub
channel — docs/architecture/07-kafka-api-contract.md §2's explicit
decision that live dashboard updates are Redis's job, never Kafka's (a
9th Kafka topic with exactly one long-lived consumer would misuse the
ingestion-pipeline tool for an internal fan-out concern). `interfaces/
ws/alerts.py` is the only subscriber.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from enum import Enum
from typing import Any

import redis.asyncio as redis

from soc_platform.incidents.domain.models import IncidentSummary

INCIDENTS_UPDATES_CHANNEL = "incidents.updates"


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return str(value)


def summary_to_dict(summary: IncidentSummary) -> dict:
    payload = dataclasses.asdict(summary)
    return json.loads(json.dumps(payload, default=_json_default))


class RedisIncidentEventPublisher:
    def __init__(self, redis_url: str) -> None:
        self._client = redis.from_url(redis_url)

    async def publish(self, summary: IncidentSummary) -> None:
        await self._client.publish(INCIDENTS_UPDATES_CHANNEL, json.dumps(summary_to_dict(summary)))

    async def close(self) -> None:
        await self._client.aclose()
