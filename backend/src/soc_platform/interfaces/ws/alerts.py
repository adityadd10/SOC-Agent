"""`WS /ws/alerts` (docs/architecture/07-kafka-api-contract.md §2/§4) — the
one Redis subscriber in this codebase. Every connected client receives
every message published on the `incidents.updates` channel, verbatim, in
real time: a genuine live incident feed, not a polling simulation.
`incidents/infrastructure/redis_publisher.py::RedisIncidentEventPublisher`
is the only writer to that channel.

**Auth**: M7 §3's "single API-key mechanism on every endpoint except
/health" applies here too, but a browser's native `WebSocket` API cannot
set custom request headers during the handshake — the key travels as a
`?api_key=` query parameter instead, the standard workaround for
browser-originated WebSocket auth. `interfaces/api/security.py`'s
`require_api_key` (a FastAPI `Depends`, HTTP-request-shaped) doesn't apply
to a `WebSocket` route at all, hence the separate, explicit check here
rather than reusing it.
"""

from __future__ import annotations

import logging

import redis.asyncio as redis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from soc_platform.incidents.infrastructure.redis_publisher import INCIDENTS_UPDATES_CHANNEL
from soc_platform.platform_core.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["alerts"])


@router.websocket("/ws/alerts")
async def alerts_stream(websocket: WebSocket) -> None:
    settings = get_settings()
    if websocket.query_params.get("api_key") != settings.api_key:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    client = redis.from_url(settings.redis_url)
    pubsub = client.pubsub()
    await pubsub.subscribe(INCIDENTS_UPDATES_CHANNEL)
    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            data = message["data"]
            await websocket.send_text(data.decode() if isinstance(data, bytes) else data)
    except WebSocketDisconnect:
        logger.info("Alert stream client disconnected.")
    finally:
        await pubsub.unsubscribe(INCIDENTS_UPDATES_CHANNEL)
        await pubsub.aclose()
        await client.aclose()
