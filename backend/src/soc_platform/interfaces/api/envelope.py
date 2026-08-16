"""The `{data, meta}` / `{error: {code, message, details}}` response
envelope docs/architecture/07-kafka-api-contract.md §3 specifies for every
`/api/v1/*` endpoint — not `/health`/`/metrics`, which are deliberately
outside both the `/api/v1` prefix and this convention (operational
endpoints a load balancer/Prometheus scraper calls, not a business
endpoint an analyst's browser calls).

**A real contract violation, caught and fixed retroactively**: Module M31
shipped `GET /api/v1/incidents/{id}` and `POST /api/v1/incidents/{id}/
approve` returning bare dicts, missing this envelope entirely — nothing
caught it at the time because M31's own live validation checked status
codes and field values, never the top-level shape. Module M32, the first
module to build a *second* `/api/v1/*` endpoint and the frontend client
that calls both, is where the inconsistency would have compounded — fixed
here, at the shared root every `/api/v1/*` router now uses, rather than
each router reinventing its own envelope.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


def envelope(data: Any, meta: dict | None = None) -> dict:
    return {"data": data, "meta": meta or {}}


def register_error_envelope(app: FastAPI) -> None:
    """Reshapes FastAPI's default `{"detail": "..."}` error body (from any
    `HTTPException`, including the ones `require_api_key` and every
    `/api/v1/*` router already raise) into M7 §3's documented
    `{"error": {"code", "message", "details"}}` shape — one handler,
    registered once, rather than every route constructing its own error
    body by hand.
    """

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.status_code,
                    "message": exc.detail,
                    "details": None,
                }
            },
            headers=exc.headers,
        )
