from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import (
    AIProviderConfig,
    AITask,
    AITaskAttempt,
    AIWorkerHeartbeat,
    OutboxEvent,
)


def _label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


async def render_ai_platform_metrics(
    session: AsyncSession,
    *,
    worker_stale_seconds: int,
) -> str:
    task_rows = (
        await session.execute(
            select(AITask.task_type, AITask.status, func.count())
            .group_by(AITask.task_type, AITask.status)
            .order_by(AITask.task_type, AITask.status)
        )
    ).all()
    outbox_rows = (
        await session.execute(
            select(OutboxEvent.status, func.count())
            .group_by(OutboxEvent.status)
            .order_by(OutboxEvent.status)
        )
    ).all()
    oldest_queued_age = await session.scalar(
        select(extract("epoch", func.now() - func.min(AITask.created_at))).where(
            AITask.status == "queued"
        )
    )
    expired_attempts = await session.scalar(
        select(func.count())
        .select_from(AITaskAttempt)
        .where(
            AITaskAttempt.status == "running",
            AITaskAttempt.lease_until < func.now(),
        )
    )
    revoked_providers = await session.scalar(
        select(func.count())
        .select_from(AIProviderConfig)
        .where(AIProviderConfig.credential_revoked_at.is_not(None))
    )
    workers = (
        await session.execute(
            select(
                AIWorkerHeartbeat.worker_id,
                AIWorkerHeartbeat.status,
                AIWorkerHeartbeat.last_seen_at,
            )
        )
    ).all()
    await session.rollback()

    lines = [
        "# HELP gametest_ai_tasks Current AI task count by task type and status.",
        "# TYPE gametest_ai_tasks gauge",
    ]
    lines.extend(
        f'gametest_ai_tasks{{task_type="{_label(task_type)}",status="{_label(status)}"}} {count}'
        for task_type, status, count in task_rows
    )
    lines.extend(
        [
            "# HELP gametest_ai_outbox_events Current Outbox event count by status.",
            "# TYPE gametest_ai_outbox_events gauge",
        ]
    )
    lines.extend(
        f'gametest_ai_outbox_events{{status="{_label(status)}"}} {count}'
        for status, count in outbox_rows
    )
    lines.extend(
        [
            "# HELP gametest_ai_oldest_queued_task_age_seconds Age of the oldest queued task.",
            "# TYPE gametest_ai_oldest_queued_task_age_seconds gauge",
            f"gametest_ai_oldest_queued_task_age_seconds {float(oldest_queued_age or 0)}",
            "# HELP gametest_ai_expired_attempt_leases Number of running attempts past lease expiry.",
            "# TYPE gametest_ai_expired_attempt_leases gauge",
            f"gametest_ai_expired_attempt_leases {int(expired_attempts or 0)}",
            "# HELP gametest_ai_revoked_provider_credentials Number of provider configs with revoked credentials.",
            "# TYPE gametest_ai_revoked_provider_credentials gauge",
            f"gametest_ai_revoked_provider_credentials {int(revoked_providers or 0)}",
            "# HELP gametest_ai_worker_up Whether a worker process heartbeat is fresh.",
            "# TYPE gametest_ai_worker_up gauge",
            "# HELP gametest_ai_worker_last_seen_timestamp_seconds Unix timestamp of the last worker process heartbeat.",
            "# TYPE gametest_ai_worker_last_seen_timestamp_seconds gauge",
        ]
    )
    now = datetime.now(UTC)
    for worker_id, worker_status, last_seen_at in workers:
        age = (now - last_seen_at).total_seconds()
        is_up = worker_status == "active" and age <= worker_stale_seconds
        worker_label = _label(worker_id)
        last_seen = last_seen_at.timestamp()
        lines.append(f'gametest_ai_worker_up{{worker_id="{worker_label}"}} {int(is_up)}')
        lines.append(
            f'gametest_ai_worker_last_seen_timestamp_seconds{{worker_id="{worker_label}"}} {last_seen}'
        )
    return "\n".join(lines) + "\n"
