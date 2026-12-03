from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.models import AIWorkerHeartbeat

logger = logging.getLogger(__name__)


async def _upsert_heartbeat(
    session_factory: async_sessionmaker[AsyncSession],
    worker_id: str,
    *,
    process_id: int | None,
    started: bool,
) -> None:
    now = datetime.now(UTC)
    values = {
        "worker_id": worker_id,
        "status": "active",
        "process_id": process_id,
        "started_at": now,
        "last_seen_at": now,
        "stopped_at": None,
    }
    updates = {
        "status": "active",
        "process_id": process_id,
        "last_seen_at": now,
        "stopped_at": None,
    }
    if started:
        updates["started_at"] = now

    async with session_factory() as session:
        statement = insert(AIWorkerHeartbeat).values(**values)
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=[AIWorkerHeartbeat.worker_id],
                set_=updates,
            )
        )
        await session.commit()


async def _mark_stopped(
    session_factory: async_sessionmaker[AsyncSession],
    worker_id: str,
) -> None:
    now = datetime.now(UTC)
    async with session_factory() as session:
        await session.execute(
            update(AIWorkerHeartbeat)
            .where(AIWorkerHeartbeat.worker_id == worker_id)
            .values(status="stopped", last_seen_at=now, stopped_at=now)
        )
        await session.commit()


async def run_worker_heartbeat(
    session_factory: async_sessionmaker[AsyncSession],
    worker_id: str,
    stop_event: asyncio.Event,
    *,
    interval_seconds: float = 10.0,
    process_id: int | None = None,
) -> None:
    """Persist process liveness independently from task Attempt heartbeats."""
    try:
        try:
            await _upsert_heartbeat(
                session_factory, worker_id, process_id=process_id, started=True
            )
        except Exception:
            logger.exception(
                "AI worker process heartbeat could not be initialized",
                extra={"worker_id": worker_id},
            )

        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except TimeoutError:
                try:
                    await _upsert_heartbeat(
                        session_factory, worker_id, process_id=process_id, started=False
                    )
                except Exception:
                    logger.exception(
                        "AI worker process heartbeat update failed",
                        extra={"worker_id": worker_id},
                    )
    finally:
        try:
            await _mark_stopped(session_factory, worker_id)
        except Exception:
            logger.exception(
                "AI worker process heartbeat could not be marked stopped",
                extra={"worker_id": worker_id},
            )
