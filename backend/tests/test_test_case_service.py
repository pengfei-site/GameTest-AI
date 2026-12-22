from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.test_cases.repository import LockedSourceTestPoint
from app.test_cases.service import (
    TestCaseGenerationService as _TestCaseGenerationService,
)
from app.test_points.service import _sha256


def _source(
    *,
    status: str = "active",
    current_version_no: int = 1,
    version_no: int = 1,
    current_content: dict[str, object] | None = None,
    version_content: dict[str, object] | None = None,
    point_id: str = "TP-AI-001",
) -> LockedSourceTestPoint:
    content = version_content or {
        "point_id": point_id,
        "requirement_id": "REQ-001",
        "category": "positive",
        "title": "Submit a refund",
        "test_objective": "Verify a refund can be submitted",
        "coverage_description": "A valid refund request is submitted",
        "priority": "P1",
        "source_rule": "A refund request can be submitted.",
    }
    point = SimpleNamespace(
        id=uuid4(),
        analysis_id=UUID(int=1),
        module_id=UUID(int=2),
        point_key="TP-0001",
        status=status,
        current_version_id=uuid4(),
        current_version_no=current_version_no,
        current_content=current_content if current_content is not None else content,
    )
    version = SimpleNamespace(
        id=point.current_version_id,
        test_point_id=point.id,
        version_no=version_no,
        content=content,
        content_sha256=_sha256(content),
    )
    return LockedSourceTestPoint(point=point, current_version=version)


class _Repository:
    def __init__(
        self,
        batch: object,
        points: list[LockedSourceTestPoint],
    ) -> None:
        self.batch = batch
        self.points = points
        self.created_snapshots: list[object] = []

    async def lock_source_batch(self, **_kwargs: object) -> object:
        return self.batch

    async def lock_source_test_points(self, **_kwargs: object) -> list[LockedSourceTestPoint]:
        return self.points

    async def create_source_snapshots(
        self,
        *,
        test_case_generation_batch: object,
        eligible_points: list[object],
        snapshot_ids: dict[UUID, UUID] | None = None,
    ) -> list[object]:
        self.created_snapshots = [
            SimpleNamespace(
                id=(snapshot_ids or {})[source.test_point_id],
                source_test_point_id=source.test_point_id,
                source_test_point_version_id=source.version_id,
                analysis_id=source.analysis_id,
                module_id=source.module_id,
                point_key=source.point_key,
                content_snapshot=source.content_snapshot,
                content_sha256=source.content_sha256,
            )
            for source in eligible_points
        ]
        return self.created_snapshots

    def verify_source_context(self, batch: object) -> bool:
        snapshot = getattr(batch, "context_snapshot", None)
        digest = getattr(batch, "context_sha256", None)
        return isinstance(snapshot, dict) and _sha256(snapshot) == digest


def _batch(status: str = "succeeded") -> SimpleNamespace:
    snapshot = {
        "business_rules": [
            {"rule_id": "REQ-001", "rule_text": "A refund request can be submitted."}
        ]
    }
    return SimpleNamespace(
        id=uuid4(),
        analysis_id=UUID(int=1),
        document_id=uuid4(),
        document_version_id=uuid4(),
        model_config_id=uuid4(),
        status=status,
        context_snapshot=snapshot,
        context_sha256=_sha256(snapshot),
    )


@pytest.mark.asyncio
async def test_service_returns_eligible_point_with_distinct_database_and_ai_ids() -> None:
    source = _source()
    service = _TestCaseGenerationService(_Repository(_batch(), [source]))  # type: ignore[arg-type]

    result = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert len(result.eligible) == 1
    assert result.eligible[0].point_key == "TP-0001"
    assert result.eligible[0].point_id == "TP-AI-001"
    assert result.eligible[0].test_point_id == source.point.id
    assert result.rejected == ()


@pytest.mark.asyncio
async def test_service_rejects_nonterminal_source_batch_status() -> None:
    service = _TestCaseGenerationService(_Repository(_batch("running"), []))  # type: ignore[arg-type]

    with pytest.raises(HTTPException) as error:
        await service.inspect_source(
            organization_id=uuid4(),
            project_id=uuid4(),
            source_test_point_batch_id=uuid4(),
        )

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "SOURCE_TEST_POINT_BATCH_NOT_READY"


@pytest.mark.asyncio
async def test_service_rejects_tampered_source_context_digest() -> None:
    batch = _batch()
    batch.context_snapshot = {"business_rules": []}
    service = _TestCaseGenerationService(_Repository(batch, []))  # type: ignore[arg-type]

    with pytest.raises(HTTPException) as error:
        await service.inspect_source(
            organization_id=uuid4(),
            project_id=uuid4(),
            source_test_point_batch_id=uuid4(),
        )

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "SOURCE_CONTEXT_INTEGRITY_FAILED"


@pytest.mark.asyncio
async def test_service_reports_inactive_point_and_projection_mismatch() -> None:
    inactive = _source(status="deleted")
    mismatched = _source()
    mismatched.point.current_content = {"tampered": True}
    service = _TestCaseGenerationService(
        _Repository(_batch(), [inactive, mismatched])  # type: ignore[arg-type]
    )

    result = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert result.eligible == ()
    assert [item.reason_code for item in result.rejected] == [
        "TEST_POINT_NOT_ACTIVE",
        "CURRENT_CONTENT_MISMATCH",
    ]


@pytest.mark.asyncio
async def test_service_rejects_current_version_number_mismatch() -> None:
    source = _source(current_version_no=2, version_no=1)
    service = _TestCaseGenerationService(_Repository(_batch(), [source]))  # type: ignore[arg-type]

    result = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert len(result.rejected) == 1
    assert result.rejected[0].reason_code == "CURRENT_VERSION_NUMBER_MISMATCH"


@pytest.mark.asyncio
async def test_service_rejects_source_rule_mismatch_against_frozen_context() -> None:
    source = _source(
        version_content={
            "point_id": "TP-AI-001",
            "requirement_id": "REQ-001",
            "category": "positive",
            "title": "Submit a refund",
            "test_objective": "Verify a refund can be submitted",
            "coverage_description": "A valid refund request is submitted",
            "priority": "P1",
            "source_rule": "A different rule.",
        }
    )
    source.point.current_content = source.current_version.content
    service = _TestCaseGenerationService(_Repository(_batch(), [source]))  # type: ignore[arg-type]

    result = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert len(result.rejected) == 1
    assert result.rejected[0].reason_code == "SOURCE_RULE_MISMATCH"


@pytest.mark.asyncio
async def test_service_rejects_current_version_content_hash_mismatch() -> None:
    source = _source()
    source.current_version.content_sha256 = "0" * 64
    service = _TestCaseGenerationService(
        _Repository(_batch(), [source])  # type: ignore[arg-type]
    )

    result = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert result.eligible == ()
    assert result.rejected[0].reason_code == "CURRENT_VERSION_HASH_MISMATCH"


@pytest.mark.asyncio
async def test_service_rejects_empty_eligible_set_without_creating_snapshots() -> None:
    repository = _Repository(_batch(), [])
    service = _TestCaseGenerationService(repository)  # type: ignore[arg-type]
    admission = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )
    g7_batch = SimpleNamespace(source_test_point_batch_id=admission.source_batch_id)

    with pytest.raises(HTTPException) as error:
        await service.create_snapshots(
            test_case_generation_batch=g7_batch,  # type: ignore[arg-type]
            admission=admission,
        )

    assert error.value.status_code == 422
    assert error.value.detail["code"] == "NO_ELIGIBLE_TEST_POINTS"
    assert repository.created_snapshots == []


@pytest.mark.asyncio
async def test_service_creates_snapshots_from_exact_admitted_version_without_commit() -> None:
    source = _source()
    repository = _Repository(_batch(), [source])
    service = _TestCaseGenerationService(repository)  # type: ignore[arg-type]
    admission = await service.inspect_source(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )
    g7_batch = SimpleNamespace(
        id=uuid4(),
        source_test_point_batch_id=admission.source_batch_id,
        organization_id=uuid4(),
        project_id=uuid4(),
    )

    snapshots = await service.create_snapshots(
        test_case_generation_batch=g7_batch,  # type: ignore[arg-type]
        admission=admission,
    )

    assert len(snapshots) == 1
    assert snapshots[0].source_test_point_version_id == admission.eligible[0].version_id
    assert snapshots[0].point_key == "TP-0001"
    assert snapshots[0].content_sha256 == _sha256(snapshots[0].content_snapshot)
