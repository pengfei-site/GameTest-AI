from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.models import AITask, AITaskAttempt, AITaskEvent, OutboxEvent


class TaskPublisher(Protocol):
    async def publish(self, task_id: UUID) -> None: ...


class OutboxDispatcher:
    """At-least-once dispatcher; publishing always happens outside the DB transaction."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        publisher: TaskPublisher,
        *,
        lease_seconds: int = 60,
        max_attempts: int = 12,
    ) -> None:
        self.session_factory = session_factory
        self.publisher = publisher
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts

    async def dispatch_once(self, *, batch_size: int = 20) -> int:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                result = await session.execute(
                    select(OutboxEvent)
                    .where(
                        or_(
                            (OutboxEvent.status == "pending")
                            & (OutboxEvent.next_attempt_at <= now),
                            (OutboxEvent.status == "dispatching") & (OutboxEvent.lease_until < now),
                        )
                    )
                    .order_by(OutboxEvent.next_attempt_at, OutboxEvent.created_at)
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
                claimed = list(result.scalars())
                for event in claimed:
                    event.status = "dispatching"
                    event.attempt_count += 1
                    event.lease_until = now + timedelta(seconds=self.lease_seconds)
                claimed_ids = [(event.id, event.task_id, event.attempt_count) for event in claimed]

        for event_id, task_id, attempt_count in claimed_ids:
            try:
                await self.publisher.publish(task_id)
            except Exception as exc:
                retry_delay = min(5 * (2 ** min(attempt_count - 1, 10)), 3600)
                async with self.session_factory() as session:
                    async with session.begin():
                        updated_event = await session.scalar(
                            select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update()
                        )
                        if updated_event is None or updated_event.status != "dispatching":
                            continue
                        updated_event.last_error = type(exc).__name__
                        updated_event.lease_until = None
                        if updated_event.attempt_count >= self.max_attempts:
                            updated_event.status = "failed"
                            task = await session.scalar(
                                select(AITask).where(AITask.id == task_id).with_for_update()
                            )
                            if task is not None and task.status == "queued":
                                task.status = "failed"
                                task.finished_at = datetime.now(UTC)
                                task.error_code = "OUTBOX_DELIVERY_FAILED"
                                task.error_message = "Task could not be dispatched"
                                last_sequence = int(
                                    await session.scalar(
                                        select(
                                            func.coalesce(func.max(AITaskEvent.sequence_no), 0)
                                        ).where(AITaskEvent.task_id == task.id)
                                    )
                                    or 0
                                )
                                session.add(
                                    AITaskEvent(
                                        task_id=task.id,
                                        sequence_no=last_sequence + 1,
                                        event_type="task.dispatch_failed",
                                        payload={"error_code": "OUTBOX_DELIVERY_FAILED"},
                                    )
                                )
                        else:
                            updated_event.status = "pending"
                            updated_event.next_attempt_at = datetime.now(UTC) + timedelta(
                                seconds=retry_delay
                            )
            else:
                async with self.session_factory() as session:
                    async with session.begin():
                        updated_event = await session.scalar(
                            select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update()
                        )
                        if updated_event is not None and updated_event.status == "dispatching":
                            updated_event.status = "dispatched"
                            updated_event.dispatched_at = datetime.now(UTC)
                            updated_event.lease_until = None
                            updated_event.last_error = None
        return len(claimed_ids)


class AITaskWorker:
    """PostgreSQL-backed task claimant and lease manager for independent worker processes."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        worker_id: str,
        lease_seconds: int = 90,
        max_attempts: int = 5,
    ) -> None:
        self.session_factory = session_factory
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts

    async def claim_one(self) -> tuple[UUID, UUID] | None:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                task = await session.scalar(
                    select(AITask)
                    .where(AITask.status == "queued", AITask.available_at <= now)
                    .order_by(AITask.created_at, AITask.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if task is None:
                    return None
                attempt_no = (
                    int(
                        await session.scalar(
                            select(func.coalesce(func.max(AITaskAttempt.attempt_no), 0)).where(
                                AITaskAttempt.task_id == task.id
                            )
                        )
                        or 0
                    )
                    + 1
                )
                task.status = "running"
                task.started_at = task.started_at or now
                attempt = AITaskAttempt(
                    task_id=task.id,
                    attempt_no=attempt_no,
                    status="running",
                    worker_id=self.worker_id,
                    heartbeat_at=now,
                    lease_until=now + timedelta(seconds=self.lease_seconds),
                )
                session.add(attempt)
                last_sequence = int(
                    await session.scalar(
                        select(func.coalesce(func.max(AITaskEvent.sequence_no), 0)).where(
                            AITaskEvent.task_id == task.id
                        )
                    )
                    or 0
                )
                session.add(
                    AITaskEvent(
                        task_id=task.id,
                        sequence_no=last_sequence + 1,
                        event_type="task.started",
                        payload={"attempt_no": attempt_no, "worker_id": self.worker_id},
                    )
                )
                await session.flush()
                return task.id, attempt.id

    async def heartbeat(self, attempt_id: UUID) -> bool:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                attempt = await session.scalar(
                    select(AITaskAttempt)
                    .where(
                        AITaskAttempt.id == attempt_id,
                        AITaskAttempt.worker_id == self.worker_id,
                        AITaskAttempt.status == "running",
                    )
                    .with_for_update()
                )
                if attempt is None:
                    return False
                attempt.heartbeat_at = now
                attempt.lease_until = now + timedelta(seconds=self.lease_seconds)
                return True

    async def finish_attempt(
        self,
        attempt_id: UUID,
        *,
        outcome: str,
        retryable: bool = False,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> str | None:
        if outcome not in {"succeeded", "partial", "failed"}:
            raise ValueError("Unsupported attempt outcome")
        async with self.session_factory() as session:
            async with session.begin():
                task_id = await session.scalar(
                    select(AITaskAttempt.task_id).where(AITaskAttempt.id == attempt_id)
                )
                if task_id is None:
                    return None
                task = await session.scalar(
                    select(AITask).where(AITask.id == task_id).with_for_update()
                )
                if task is None:
                    return None
                attempt = await session.scalar(
                    select(AITaskAttempt)
                    .where(
                        AITaskAttempt.id == attempt_id,
                        AITaskAttempt.worker_id == self.worker_id,
                        AITaskAttempt.status == "running",
                    )
                    .with_for_update()
                )
                now = datetime.now(UTC)
                if (
                    attempt is None
                    or attempt.lease_until is None
                    or attempt.lease_until <= now
                    or task.status not in {"running", "cancel_requested"}
                ):
                    return None

                if task.status == "cancel_requested":
                    attempt.status = "cancelled"
                    task.status = "cancelled"
                    event_type = "task.cancelled"
                elif outcome == "failed" and retryable and attempt.attempt_no < self.max_attempts:
                    attempt.status = "failed"
                    task.status = "queued"
                    event_type = "task.retry_scheduled"
                    retry_delay = min(5 * (2 ** min(attempt.attempt_no - 1, 10)), 3600)
                    retry_at = now + timedelta(seconds=retry_delay)
                    task.available_at = retry_at
                    session.add(
                        OutboxEvent(
                            organization_id=task.organization_id,
                            task_id=task.id,
                            event_type=f"task.retry.{attempt.attempt_no}",
                            payload={
                                "task_id": str(task.id),
                                "attempt_no": attempt.attempt_no + 1,
                            },
                            status="pending",
                            next_attempt_at=retry_at,
                        )
                    )
                else:
                    attempt.status = (
                        "succeeded" if outcome in {"succeeded", "partial"} else "failed"
                    )
                    task.status = outcome
                    event_type = f"task.{outcome}"

                attempt.finished_at = now
                attempt.error_code = error_code
                attempt.error_message = error_message
                if task.status in {"succeeded", "partial", "failed", "cancelled"}:
                    task.finished_at = now
                else:
                    task.finished_at = None
                task.error_code = error_code
                task.error_message = error_message
                last_sequence = int(
                    await session.scalar(
                        select(func.coalesce(func.max(AITaskEvent.sequence_no), 0)).where(
                            AITaskEvent.task_id == task.id
                        )
                    )
                    or 0
                )
                session.add(
                    AITaskEvent(
                        task_id=task.id,
                        sequence_no=last_sequence + 1,
                        event_type=event_type,
                        payload={
                            "attempt_no": attempt.attempt_no,
                            "to_status": task.status,
                            "error_code": error_code,
                        },
                    )
                )
                return task.status

    async def recover_expired_leases(self) -> int:
        now = datetime.now(UTC)
        recovered = 0
        async with self.session_factory() as session:
            async with session.begin():
                tasks_result = await session.execute(
                    select(AITask)
                    .join(AITaskAttempt, AITaskAttempt.task_id == AITask.id)
                    .where(
                        AITask.status.in_({"running", "cancel_requested"}),
                        AITaskAttempt.status == "running",
                        AITaskAttempt.lease_until < now,
                    )
                    .order_by(AITaskAttempt.lease_until)
                    .limit(100)
                    .with_for_update(of=AITask, skip_locked=True)
                )
                tasks = list(tasks_result.scalars().unique())
                for task in tasks:
                    attempt = await session.scalar(
                        select(AITaskAttempt)
                        .where(
                            AITaskAttempt.task_id == task.id,
                            AITaskAttempt.status == "running",
                            AITaskAttempt.lease_until < now,
                        )
                        .order_by(AITaskAttempt.attempt_no.desc())
                        .limit(1)
                        .with_for_update()
                    )
                    if attempt is None:
                        continue
                    attempt.status = "failed"
                    attempt.finished_at = now
                    attempt.error_code = "WORKER_LEASE_EXPIRED"
                    attempt.error_message = "Worker lease expired"
                    if task.status == "cancel_requested":
                        attempt.status = "cancelled"
                        task.status = "cancelled"
                        task.finished_at = now
                    else:
                        total_attempts = int(
                            await session.scalar(
                                select(func.count(AITaskAttempt.id)).where(
                                    AITaskAttempt.task_id == task.id
                                )
                            )
                            or 0
                        )
                        task.status = "failed" if total_attempts >= self.max_attempts else "queued"
                        if task.status == "failed":
                            task.error_code = "MAX_ATTEMPTS_EXCEEDED"
                            task.error_message = "Task exhausted its retry attempts"
                            task.finished_at = now
                        else:
                            task.finished_at = None
                            retry_delay = min(5 * (2 ** min(attempt.attempt_no - 1, 10)), 3600)
                            task.available_at = now + timedelta(seconds=retry_delay)
                    last_sequence = int(
                        await session.scalar(
                            select(func.coalesce(func.max(AITaskEvent.sequence_no), 0)).where(
                                AITaskEvent.task_id == task.id
                            )
                        )
                        or 0
                    )
                    session.add(
                        AITaskEvent(
                            task_id=task.id,
                            sequence_no=last_sequence + 1,
                            event_type="task.lease_expired",
                            payload={"attempt_no": attempt.attempt_no, "next_status": task.status},
                        )
                    )
                    if task.status == "queued":
                        session.add(
                            OutboxEvent(
                                organization_id=task.organization_id,
                                task_id=task.id,
                                event_type=f"task.retry.{attempt.attempt_no}",
                                payload={
                                    "task_id": str(task.id),
                                    "attempt_no": attempt.attempt_no + 1,
                                },
                                status="pending",
                                next_attempt_at=task.available_at,
                            )
                        )
                    recovered += 1
        return recovered
