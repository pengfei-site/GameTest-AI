from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import AITask, AITaskEvent, IdempotencyRecord, OutboxEvent
from app.requirements.models import RequirementAnalysis

_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"running", "cancelled"},
    "running": {"queued", "succeeded", "partial", "failed", "cancel_requested", "cancelled"},
    "cancel_requested": {"cancelled"},
    "succeeded": set(),
    "partial": set(),
    "failed": set(),
    "cancelled": set(),
}


def canonical_request_hash(payload: object) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class AITaskService:
    """Owns task state, append-only events, and atomic task/outbox/idempotency creation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _existing_idempotency(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        endpoint_key: str,
        idempotency_key: str,
        request_hash: str,
        legacy_request_hash: str | None = None,
    ) -> AITask | None:
        result = await self.session.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.organization_id == organization_id,
                IdempotencyRecord.actor_user_id == actor_user_id,
                IdempotencyRecord.endpoint_key == endpoint_key,
                IdempotencyRecord.idempotency_key == idempotency_key,
                IdempotencyRecord.expires_at > datetime.now(UTC),
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        if record.request_hash != request_hash and record.request_hash != legacy_request_hash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "IDEMPOTENCY_KEY_REUSED",
                    "message": "Idempotency key was used with a different request",
                },
            )
        task = await self.session.get(AITask, record.resource_id)
        if task is None or task.organization_id != organization_id:
            raise HTTPException(
                status_code=409, detail="Idempotency resource is no longer available"
            )
        return task

    async def create_task(
        self,
        *,
        organization_id: UUID,
        project_id: UUID | None,
        actor_user_id: UUID,
        task_type: str,
        idempotency_key: str,
        endpoint_key: str,
        request_hash: str,
        business_type: str,
        business_id: UUID,
        model_config_id: UUID,
        prompt_version_id: UUID,
        execution_snapshot: dict[str, object],
        task_id: UUID | None = None,
        idempotency_ttl: timedelta = timedelta(hours=24),
        legacy_request_hash: str | None = None,
    ) -> AITask:
        existing = await self._existing_idempotency(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            endpoint_key=endpoint_key,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            legacy_request_hash=legacy_request_hash,
        )
        if existing is not None:
            return existing

        await self.session.execute(
            delete(IdempotencyRecord).where(
                IdempotencyRecord.organization_id == organization_id,
                IdempotencyRecord.actor_user_id == actor_user_id,
                IdempotencyRecord.endpoint_key == endpoint_key,
                IdempotencyRecord.idempotency_key == idempotency_key,
                IdempotencyRecord.expires_at <= datetime.now(UTC),
            )
        )
        task = AITask(
            id=task_id or uuid4(),
            organization_id=organization_id,
            project_id=project_id,
            task_type=task_type,
            status="queued",
            idempotency_key=idempotency_key,
            business_type=business_type,
            business_id=business_id,
            model_config_id=model_config_id,
            prompt_version_id=prompt_version_id,
            execution_snapshot=execution_snapshot,
            created_by=actor_user_id,
        )
        self.session.add(task)
        await self.session.flush()
        self.session.add(
            IdempotencyRecord(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                endpoint_key=endpoint_key,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                response_status=202,
                response_body={"task_id": str(task.id), "status": "queued"},
                resource_type="ai_task",
                resource_id=task.id,
                expires_at=datetime.now(UTC) + idempotency_ttl,
            )
        )
        self.session.add(
            OutboxEvent(
                organization_id=organization_id,
                task_id=task.id,
                event_type="task.queued",
                payload={"task_id": str(task.id)},
                status="pending",
            )
        )
        self.session.add(
            AITaskEvent(
                task_id=task.id,
                sequence_no=1,
                event_type="task.queued",
                payload={"status": "queued"},
            )
        )
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            existing = await self._existing_idempotency(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                endpoint_key=endpoint_key,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                legacy_request_hash=legacy_request_hash,
            )
            if existing is not None:
                return existing
            raise
        await self.session.refresh(task)
        return task

    async def append_event(
        self, task_id: UUID, event_type: str, payload: dict[str, object]
    ) -> AITaskEvent:
        task_result = await self.session.execute(
            select(AITask).where(AITask.id == task_id).with_for_update()
        )
        if task_result.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="AI task not found")
        last_sequence = await self.session.scalar(
            select(func.coalesce(func.max(AITaskEvent.sequence_no), 0)).where(
                AITaskEvent.task_id == task_id
            )
        )
        event = AITaskEvent(
            task_id=task_id,
            sequence_no=int(last_sequence or 0) + 1,
            event_type=event_type,
            payload=payload,
        )
        self.session.add(event)
        await self.session.flush()
        return event

    async def transition(
        self,
        task_id: UUID,
        target_status: str,
        *,
        event_type: str,
        payload: dict[str, object] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> AITask:
        result = await self.session.execute(
            select(AITask).where(AITask.id == task_id).with_for_update()
        )
        task = result.scalar_one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="AI task not found")
        if target_status not in _ALLOWED_TRANSITIONS.get(task.status, set()):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "INVALID_TASK_TRANSITION",
                    "message": f"Cannot transition task from {task.status} to {target_status}",
                },
            )
        now = datetime.now(UTC)
        previous_status = task.status
        task.status = target_status
        if target_status == "running" and task.started_at is None:
            task.started_at = now
        if target_status in {"succeeded", "partial", "failed", "cancelled"}:
            task.finished_at = now
        if target_status == "cancel_requested":
            task.cancel_requested_at = now
        if target_status == "cancelled" and task.business_type == "requirement_analysis":
            analysis = await self.session.scalar(
                select(RequirementAnalysis)
                .where(RequirementAnalysis.ai_task_id == task.id)
                .with_for_update()
            )
            if analysis is not None and analysis.status in {"queued", "running"}:
                analysis.status = "cancelled"
                analysis.finished_at = now
        task.error_code = error_code
        task.error_message = error_message
        if previous_status == "queued" and target_status == "cancelled":
            pending_outbox = await self.session.execute(
                select(OutboxEvent)
                .where(
                    OutboxEvent.task_id == task_id,
                    OutboxEvent.status.in_({"pending", "dispatching"}),
                )
                .with_for_update()
            )
            for outbox_event in pending_outbox.scalars():
                outbox_event.status = "failed"
                outbox_event.lease_until = None
                outbox_event.last_error = "Task cancelled before dispatch"
        await self.append_event(
            task_id,
            event_type,
            {**(payload or {}), "from_status": previous_status, "to_status": target_status},
        )
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def request_cancel(self, task_id: UUID) -> AITask:
        result = await self.session.execute(
            select(AITask).where(AITask.id == task_id).with_for_update()
        )
        task = result.scalar_one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="AI task not found")
        if task.status == "queued":
            return await self.transition(task_id, "cancelled", event_type="task.cancelled")
        if task.status == "running":
            return await self.transition(
                task_id, "cancel_requested", event_type="task.cancel_requested"
            )
        if task.status == "cancel_requested":
            return task
        raise HTTPException(status_code=409, detail="Task cannot be cancelled in its current state")
