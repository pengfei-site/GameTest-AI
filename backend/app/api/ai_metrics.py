from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response

from app.ai_platform.metrics import render_ai_platform_metrics
from app.core.config import Settings, get_settings

router = APIRouter(tags=["Internal Metrics"])


@router.get("/internal/metrics/ai-platform", include_in_schema=False)
async def ai_platform_metrics(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    metrics_token: Annotated[str | None, Header(alias="X-Metrics-Token")] = None,
) -> Response:
    configured_token = settings.ai_metrics_token
    if configured_token is None:
        raise HTTPException(status_code=404, detail="Not found")
    if metrics_token is None or not hmac.compare_digest(
        metrics_token, configured_token.get_secret_value()
    ):
        raise HTTPException(status_code=403, detail="Metrics access denied")

    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        body = await render_ai_platform_metrics(
            session,
            worker_stale_seconds=settings.ai_worker_process_heartbeat_stale_seconds,
        )
    return Response(
        content=body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
