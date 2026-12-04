from __future__ import annotations

from dataclasses import dataclass
from copy import deepcopy
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.test_cases.models import TestCaseGenerationBatch, TestPointSnapshot
from app.test_cases.repository import (
    LockedSourceTestPoint,
    TestCaseGenerationRepository,
)
from app.test_points.service import _sha256
from app.test_points.validator import TestPointContentValidator


@dataclass(frozen=True, slots=True)
class EligibleSourceTestPoint:
    """Validated G6 point with both its database key and AI-authored identifier."""

    test_point_id: UUID
    point_key: str
    point_id: str
    version_id: UUID
    version_no: int
    content_snapshot: dict[str, Any]
    content_sha256: str


@dataclass(frozen=True, slots=True)
class RejectedSourceTestPoint:
    test_point_id: UUID
    point_key: str
    reason_code: str
    message: str


@dataclass(frozen=True, slots=True)
class SourceAdmissionResult:
    source_batch_id: UUID
    source_context_sha256: str
    eligible: tuple[EligibleSourceTestPoint, ...]
    rejected: tuple[RejectedSourceTestPoint, ...]


class TestCaseGenerationService:
    """Performs read-only, locked G6 source admission for G7 generation."""

    ALLOWED_SOURCE_BATCH_STATUSES = frozenset({"succeeded", "partial"})

    def __init__(
        self,
        repository: TestCaseGenerationRepository,
        validator: TestPointContentValidator | None = None,
    ) -> None:
        self.repository = repository
        self.validator = validator or TestPointContentValidator()

    async def inspect_source(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
    ) -> SourceAdmissionResult:
        """Lock the source chain and return eligible points plus explicit exclusions.

        The caller owns the transaction. It must keep that transaction open until
        the eventual immutable TestPointSnapshot rows have been inserted.
        """
        batch = await self.repository.lock_source_batch(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        if batch is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "SOURCE_TEST_POINT_BATCH_NOT_FOUND",
                    "message": "Source TestPoint generation batch was not found in this project",
                },
            )
        if batch.status not in self.ALLOWED_SOURCE_BATCH_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_TEST_POINT_BATCH_NOT_READY",
                    "message": "Only succeeded or partial TestPoint batches can be used",
                    "source_status": batch.status,
                },
            )
        if not self.repository.verify_source_context(batch):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_CONTEXT_INTEGRITY_FAILED",
                    "message": "The immutable source context snapshot failed its SHA-256 check",
                },
            )

        context_snapshot: Any = batch.context_snapshot
        business_rules = context_snapshot.get("business_rules")
        if not isinstance(business_rules, list):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_CONTEXT_INVALID",
                    "message": "The frozen source context does not contain business_rules",
                },
            )

        locked_points = await self.repository.lock_source_test_points(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        eligible: list[EligibleSourceTestPoint] = []
        rejected: list[RejectedSourceTestPoint] = []
        seen_ai_point_ids: set[str] = set()

        for source in locked_points:
            decision = self._inspect_point(
                source=source,
                context_snapshot=context_snapshot,
                seen_ai_point_ids=seen_ai_point_ids,
            )
            if isinstance(decision, EligibleSourceTestPoint):
                eligible.append(decision)
            else:
                rejected.append(decision)

        return SourceAdmissionResult(
            source_batch_id=batch.id,
            source_context_sha256=batch.context_sha256,
            eligible=tuple(eligible),
            rejected=tuple(rejected),
        )

    def _inspect_point(
        self,
        *,
        source: LockedSourceTestPoint,
        context_snapshot: dict[str, Any],
        seen_ai_point_ids: set[str],
    ) -> EligibleSourceTestPoint | RejectedSourceTestPoint:
        point = source.point

        def reject(code: str, message: str) -> RejectedSourceTestPoint:
            return RejectedSourceTestPoint(
                test_point_id=point.id,
                point_key=point.point_key,
                reason_code=code,
                message=message,
            )

        if point.status != "active":
            return reject("TEST_POINT_NOT_ACTIVE", "Only active TestPoints are eligible")
        version = source.current_version
        if version is None:
            return reject(
                "CURRENT_VERSION_MISSING",
                "The TestPoint current_version_id does not resolve in this project",
            )
        if version.test_point_id != point.id:
            return reject(
                "CURRENT_VERSION_OWNERSHIP_MISMATCH",
                "The current version does not belong to this TestPoint",
            )
        if version.version_no != point.current_version_no:
            return reject(
                "CURRENT_VERSION_NUMBER_MISMATCH",
                "The current version number does not match the TestPoint projection",
            )
        if version.content != point.current_content:
            return reject(
                "CURRENT_CONTENT_MISMATCH",
                "The current content projection differs from the immutable version content",
            )
        if _sha256(version.content) != version.content_sha256:
            return reject(
                "CURRENT_VERSION_HASH_MISMATCH",
                "The immutable current version content failed its SHA-256 check",
            )

        content = version.content
        if not isinstance(content, dict):
            return reject(
                "CURRENT_VERSION_CONTENT_INVALID",
                "The current TestPoint version content is not an object",
            )
        ai_point_id = content.get("point_id")
        if not isinstance(ai_point_id, str) or not ai_point_id.strip():
            return reject("AI_POINT_ID_MISSING", "The G6 AI point_id is missing")
        if ai_point_id in seen_ai_point_ids:
            return reject("DUPLICATE_AI_POINT_ID", "The G6 AI point_id is duplicated")
        ai_point_id = ai_point_id.strip()
        seen_ai_point_ids.add(ai_point_id)

        validation = self.validator.validate(
            {"module": "source", "points": [content]},
            context_snapshot,
        )
        if validation.get("passed") is not True:
            errors = validation.get("errors")
            first_error = errors[0] if isinstance(errors, list) and errors else {}
            raw_code = first_error.get("code") if isinstance(first_error, dict) else None
            raw_message = first_error.get("message") if isinstance(first_error, dict) else None
            code = raw_code if isinstance(raw_code, str) else "TEST_POINT_VALIDATION_FAILED"
            message = (
                raw_message
                if isinstance(raw_message, str)
                else "The TestPoint failed the frozen G6 content validator"
            )
            return reject(code, message)

        return EligibleSourceTestPoint(
            test_point_id=point.id,
            point_key=point.point_key,
            point_id=ai_point_id,
            version_id=version.id,
            version_no=version.version_no,
            content_snapshot=content,
            content_sha256=version.content_sha256,
        )


    async def create_snapshots(
        self,
        *,
        test_case_generation_batch: TestCaseGenerationBatch,
        admission: SourceAdmissionResult,
    ) -> list[TestPointSnapshot]:
        """Create all eligible immutable snapshots inside the caller's transaction.

        Source locks acquired by inspect_source must still be held. The method
        flushes but never commits; the caller commits or rolls back the entire
        Batch + Snapshot + subsequent Item / Task / Outbox write set atomically.
        """
        if test_case_generation_batch.source_test_point_batch_id != admission.source_batch_id:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_BATCH_BINDING_MISMATCH",
                    "message": "The G7 batch does not reference the admitted G6 source batch",
                },
            )
        if not admission.eligible:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "NO_ELIGIBLE_TEST_POINTS",
                    "message": "No eligible TestPoints remain after source validation",
                },
            )
        for source in admission.eligible:
            if _sha256(source.content_snapshot) != source.content_sha256:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "SOURCE_SNAPSHOT_HASH_MISMATCH",
                        "message": "An admitted source content snapshot no longer matches its hash",
                        "test_point_id": str(source.test_point_id),
                    },
                )
        # Defensive deep copies prevent accidental in-memory mutation from
        # leaking into the JSONB payload before the transaction is flushed.
        stable_sources = [
            EligibleSourceTestPoint(
                test_point_id=source.test_point_id,
                point_key=source.point_key,
                point_id=source.point_id,
                version_id=source.version_id,
                version_no=source.version_no,
                content_snapshot=deepcopy(source.content_snapshot),
                content_sha256=source.content_sha256,
            )
            for source in admission.eligible
        ]
        return await self.repository.create_source_snapshots(
            test_case_generation_batch=test_case_generation_batch,
            eligible_points=stable_sources,
        )
