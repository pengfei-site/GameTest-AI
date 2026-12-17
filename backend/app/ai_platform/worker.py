from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

import asyncpg  # type: ignore[import-untyped]
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.execution import TaskResultWriter
from app.ai_platform.models import AITask, AITaskAttempt, AITaskEvent, OutboxEvent
from app.ai_platform.provider_adapters import ProviderExecutionError


class TaskPublisher(Protocol):
    async def publish(self, task_id: UUID) -> None: ...


class AITaskExecutor(Protocol):
    async def execute(
        self, *, organization_id: UUID, execution_snapshot: dict[str, object]
    ) -> dict[str, object]: ...


logger = logging.getLogger(__name__)


class OutboxDispatcher:
    """At-least-once dispatcher; publishing always happens outside the DB transaction."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        publisher: TaskPublisher,
        *,
        lease_seconds: int = 60,
        max_attempts: int = 12,
        result_writer: TaskResultWriter | None = None,
        organization_id: UUID | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.publisher = publisher
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.result_writer = result_writer
        self.organization_id = organization_id

    async def dispatch_once(self, *, batch_size: int = 20, task_id: UUID | None = None) -> int:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                exhausted_result = await session.execute(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.attempt_count >= self.max_attempts,
                        *([OutboxEvent.task_id == task_id] if task_id is not None else []),
                        *(
                            [OutboxEvent.organization_id == self.organization_id]
                            if self.organization_id is not None
                            else []
                        ),
                        or_(
                            (OutboxEvent.status == "pending")
                            & (OutboxEvent.next_attempt_at <= now),
                            (OutboxEvent.status == "dispatching")
                            & (OutboxEvent.lease_until.is_not(None))
                            & (OutboxEvent.lease_until <= now),
                        ),
                    )
                    .order_by(OutboxEvent.next_attempt_at, OutboxEvent.created_at)
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
                for exhausted_event in exhausted_result.scalars():
                    exhausted_event.status = "failed"
                    exhausted_event.lease_until = None
                    exhausted_event.last_error = "MAX_ATTEMPTS_EXCEEDED"
                    task = await session.scalar(
                        select(AITask).where(AITask.id == exhausted_event.task_id).with_for_update()
                    )
                    if task is not None and task.status == "queued":
                        task.status = "failed"
                        task.finished_at = now
                        task.error_code = "OUTBOX_DELIVERY_FAILED"
                        task.error_message = "Task could not be dispatched"
                        if self.result_writer is not None and task.business_type in {
                            "test_point_generation",
                            "test_case_generation",
                        }:
                            await self.result_writer.apply(
                                session, task, outcome="failed", result=None
                            )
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
                                event_type="task.dispatch_failed",
                                payload={"error_code": "OUTBOX_DELIVERY_FAILED"},
                            )
                        )

                result = await session.execute(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.attempt_count < self.max_attempts,
                        *([OutboxEvent.task_id == task_id] if task_id is not None else []),
                        *(
                            [OutboxEvent.organization_id == self.organization_id]
                            if self.organization_id is not None
                            else []
                        ),
                        or_(
                            (OutboxEvent.status == "pending")
                            & (OutboxEvent.next_attempt_at <= now),
                            (OutboxEvent.status == "dispatching")
                            & (OutboxEvent.lease_until.is_not(None))
                            & (OutboxEvent.lease_until <= now),
                        ),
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
                                if self.result_writer is not None and task.business_type in {
                                    "test_point_generation",
                                    "test_case_generation",
                                }:
                                    await self.result_writer.apply(
                                        session, task, outcome="failed", result=None
                                    )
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
        result_writer: TaskResultWriter | None = None,
        organization_id: UUID | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.result_writer = result_writer
        self.organization_id = organization_id

    async def claim_one(
        self, *, task_id: UUID | None = None, task_type: str | None = None
    ) -> tuple[UUID, UUID] | None:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                filters = [AITask.status == "queued", AITask.available_at <= now]
                if self.organization_id is not None:
                    filters.append(AITask.organization_id == self.organization_id)
                if task_id is not None:
                    filters.append(AITask.id == task_id)
                if task_type is not None:
                    filters.append(AITask.task_type == task_type)
                task = await session.scalar(
                    select(AITask)
                    .where(*filters)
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
                on_claim = getattr(self.result_writer, "on_claim", None)
                if callable(on_claim):
                    try:
                        async with session.begin_nested():
                            await on_claim(session, task)
                    except Exception:
                        attempt.status = "failed"
                        attempt.finished_at = now
                        attempt.error_code = "BUSINESS_PROJECTION_INVALID"
                        attempt.error_message = "Task business projection could not be initialized"
                        task.status = "failed"
                        task.finished_at = now
                        task.error_code = "BUSINESS_PROJECTION_INVALID"
                        task.error_message = "Task business projection could not be initialized"
                        logger.exception(
                            "AI task business projection initialization failed",
                            extra={"task_id": str(task.id)},
                        )
                        session.add(
                            AITaskEvent(
                                task_id=task.id,
                                sequence_no=last_sequence + 1,
                                event_type="task.claim_failed",
                                payload={
                                    "attempt_no": attempt_no,
                                    "error_code": "BUSINESS_PROJECTION_INVALID",
                                },
                            )
                        )
                        await session.flush()
                        return None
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
        result: dict[str, object] | None = None,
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
                result_write_failed = False
                if self.result_writer is not None and (
                    (
                        task.business_type == "requirement_analysis"
                        and task.status in {"succeeded", "failed", "cancelled"}
                    )
                    or (
                        task.business_type in {"test_point_generation", "test_case_generation"}
                        and task.status in {"succeeded", "partial", "failed", "cancelled"}
                    )
                ):
                    try:
                        async with session.begin_nested():
                            await self.result_writer.apply(
                                session,
                                task,
                                outcome=task.status,
                                result=result,
                            )
                    except Exception:
                        result_write_failed = True
                        task.status = "failed"
                        attempt.status = "failed"
                        event_type = "task.failed"
                        task.error_code = "RESULT_PERSISTENCE_FAILED"
                        task.error_message = "Task result could not be persisted"
                        logger.exception(
                            "Task result persistence failed",
                            extra={"task_id": str(task.id)},
                        )
                        try:
                            async with session.begin_nested():
                                await self.result_writer.apply(
                                    session,
                                    task,
                                    outcome="failed",
                                    result=None,
                                )
                        except Exception:
                            logger.exception(
                                "Task failure projection persistence failed",
                                extra={"task_id": str(task.id)},
                            )
                last_sequence = int(
                    await session.scalar(
                        select(func.coalesce(func.max(AITaskEvent.sequence_no), 0)).where(
                            AITaskEvent.task_id == task.id
                        )
                    )
                    or 0
                )
                generation_diagnostics: dict[str, object] | None = None
                if isinstance(result, dict):
                    if isinstance(result.get("generation_attempts"), list):
                        generation_diagnostics = {
                            "generation_attempt_count": result.get("generation_attempt_count", 1),
                            "generation_attempts": result["generation_attempts"],
                        }
                    else:
                        snapshot_results = result.get("snapshot_results")
                        if isinstance(snapshot_results, list):
                            diagnostic_items: list[dict[str, object]] = []
                            for entry in snapshot_results:
                                if not isinstance(entry, dict):
                                    continue
                                attempts = entry.get("generation_attempts")
                                if not isinstance(attempts, list):
                                    continue
                                diagnostic_items.append(
                                    {
                                        "snapshot_id": entry.get("snapshot_id"),
                                        "generation_attempt_count": entry.get(
                                            "generation_attempt_count", 1
                                        ),
                                        "generation_attempts": attempts,
                                    }
                                )
                            generation_diagnostics = {"items": diagnostic_items}
                event_payload: dict[str, object] = {
                    "attempt_no": attempt.attempt_no,
                    "to_status": task.status,
                    "error_code": task.error_code,
                    "result_write_failed": result_write_failed,
                }
                if generation_diagnostics is not None:
                    event_payload["generation_diagnostics"] = generation_diagnostics
                session.add(
                    AITaskEvent(
                        task_id=task.id,
                        sequence_no=last_sequence + 1,
                        event_type=event_type,
                        payload=event_payload,
                    )
                )
                return task.status

    async def recover_expired_leases(self, *, task_id: UUID | None = None) -> int:
        now = datetime.now(UTC)
        recovered = 0
        async with self.session_factory() as session:
            async with session.begin():
                tasks_result = await session.execute(
                    select(AITask)
                    .join(AITaskAttempt, AITaskAttempt.task_id == AITask.id)
                    .where(
                        AITask.status.in_({"running", "cancel_requested"}),
                        *([AITask.id == task_id] if task_id is not None else []),
                        *(
                            [AITask.organization_id == self.organization_id]
                            if self.organization_id is not None
                            else []
                        ),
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
                    result_write_failed = False
                    if (
                        self.result_writer is not None
                        and task.business_type
                        in {"requirement_analysis", "test_point_generation", "test_case_generation"}
                        and task.status in {"failed", "cancelled"}
                    ):
                        try:
                            # A malformed legacy/business record must not roll back recovery
                            # for unrelated tasks or terminate the entire Worker process.
                            async with session.begin_nested():
                                await self.result_writer.apply(
                                    session,
                                    task,
                                    outcome=task.status,
                                    result=None,
                                )
                        except Exception:
                            result_write_failed = True
                            task.error_code = "RESULT_PERSISTENCE_FAILED"
                            task.error_message = "Task result could not be persisted"
                            logger.exception(
                                "Expired task result persistence failed",
                                extra={"task_id": str(task.id)},
                            )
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
                            payload={
                                "attempt_no": attempt.attempt_no,
                                "next_status": task.status,
                                "result_write_failed": result_write_failed,
                            },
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


class PostgresNotifyPublisher:
    """Publishes a lightweight PostgreSQL wake-up; workers retain database polling fallback."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def publish(self, task_id: UUID) -> None:
        async with self.session_factory() as session:
            await session.execute(
                text("SELECT pg_notify('gametest_ai_task_ready', :payload)"),
                {"payload": str(task_id)},
            )
            await session.commit()


class OutboxDispatcherRuntime:
    def __init__(
        self,
        dispatcher: OutboxDispatcher,
        *,
        poll_interval_seconds: float = 1.0,
    ) -> None:
        self.dispatcher = dispatcher
        self.poll_interval_seconds = poll_interval_seconds

    async def run(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            dispatched = await self.dispatcher.dispatch_once()
            if dispatched == 0:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=self.poll_interval_seconds)
                except TimeoutError:
                    pass


class AITaskRuntime:
    """Long-running task consumer with independent heartbeat and graceful shutdown."""

    def __init__(
        self,
        worker: AITaskWorker,
        executor: AITaskExecutor,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        poll_interval_seconds: float = 1.0,
        heartbeat_interval_seconds: float = 25.0,
        task_type: str | None = None,
        task_id: UUID | None = None,
    ) -> None:
        self.worker = worker
        self.executor = executor
        self.session_factory = session_factory
        self.poll_interval_seconds = poll_interval_seconds
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.task_type = task_type
        self.task_id = task_id

    async def _load_execution_context(self, task_id: UUID) -> tuple[UUID, dict[str, object]] | None:
        async with self.session_factory() as session:
            task = await session.get(AITask, task_id)
            if task is None:
                return None
            context = (task.organization_id, dict(task.execution_snapshot))
            await session.rollback()
            return context

    async def _heartbeat(self, attempt_id: UUID, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self.heartbeat_interval_seconds)
            except TimeoutError:
                if not await self.worker.heartbeat(attempt_id):
                    return

    async def _process(self, task_id: UUID, attempt_id: UUID) -> None:
        context = await self._load_execution_context(task_id)
        if context is None:
            return
        organization_id, execution_snapshot = context
        heartbeat_stop = asyncio.Event()
        heartbeat_task = asyncio.create_task(self._heartbeat(attempt_id, heartbeat_stop))
        try:
            result = await self.executor.execute(
                organization_id=organization_id,
                execution_snapshot=execution_snapshot,
            )
            await self.worker.finish_attempt(
                attempt_id,
                outcome="succeeded",
                result=result,
            )
        except ProviderExecutionError as exc:
            await self.worker.finish_attempt(
                attempt_id,
                outcome="failed",
                retryable=exc.retryable,
                error_code=exc.code,
                error_message=str(exc),
            )
        except Exception:
            logger.error(
                "AI task execution failed",
                extra={"task_id": str(task_id), "error_code": "AI_TASK_EXECUTION_FAILED"},
            )
            await self.worker.finish_attempt(
                attempt_id,
                outcome="failed",
                retryable=False,
                error_code="AI_TASK_EXECUTION_FAILED",
                error_message="Task execution failed",
            )
        finally:
            heartbeat_stop.set()
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

    async def run(self, stop_event: asyncio.Event, wake_event: asyncio.Event | None = None) -> None:
        loop = asyncio.get_running_loop()
        last_recovery = 0.0
        while not stop_event.is_set():
            now = loop.time()
            if now - last_recovery >= min(self.worker.lease_seconds / 2, 30):
                await self.worker.recover_expired_leases()
                last_recovery = now
            claimed = await self.worker.claim_one(task_type=self.task_type, task_id=self.task_id)
            if claimed is None:
                if wake_event is None:
                    try:
                        await asyncio.wait_for(
                            stop_event.wait(), timeout=self.poll_interval_seconds
                        )
                    except TimeoutError:
                        pass
                else:
                    wake_task = asyncio.create_task(wake_event.wait())
                    stop_task = asyncio.create_task(stop_event.wait())
                    done, pending = await asyncio.wait(
                        {wake_task, stop_task},
                        timeout=self.poll_interval_seconds,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if wake_task in done:
                        wake_event.clear()
                    for pending_task in pending:
                        pending_task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                continue
            task_id, attempt_id = claimed
            await self._process(task_id, attempt_id)


class PostgresNotifyListener:
    """Wakes the polling consumer on committed outbox notifications."""

    def __init__(
        self,
        database_url: str,
        *,
        application_name: str = "gametest-ai-task-listener",
    ) -> None:
        self.database_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        self.application_name = application_name[:63]

    async def run(self, stop_event: asyncio.Event, wake_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            connection = None
            try:
                connection = await asyncpg.connect(self.database_url)
                connection_closed = asyncio.Event()
                connection.add_termination_listener(
                    lambda _connection, closed_event=connection_closed: closed_event.set()
                )
                await connection.add_listener(
                    "gametest_ai_task_ready",
                    lambda _connection, _pid, _channel, _payload: wake_event.set(),
                )
                await connection.execute(
                    "SELECT set_config('application_name', $1, false)",
                    self.application_name,
                )
                stop_task = asyncio.create_task(stop_event.wait())
                connection_closed_task = asyncio.create_task(connection_closed.wait())
                done, pending = await asyncio.wait(
                    {stop_task, connection_closed_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                if connection_closed_task in done and not stop_event.is_set():
                    raise ConnectionError("PostgreSQL task notification listener was terminated")
            except Exception:
                logger.error("PostgreSQL task notification listener disconnected")
            finally:
                if connection is not None:
                    try:
                        await connection.close()
                    except Exception:
                        logger.debug(
                            "PostgreSQL listener close after disconnect failed", exc_info=True
                        )
            if not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=5)
                except TimeoutError:
                    pass
