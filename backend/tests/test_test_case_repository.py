from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import Select

from app.test_cases.repository import _TestCaseGenerationRepository as __TestCaseGenerationRepository
from app.test_points.service import _sha256


class _ScalarResult:
    def scalar_one_or_none(self) -> None:
        return None

    def scalars(self) -> _ScalarResult:
        return self

    def all(self) -> list[object]:
        return []


class _CaptureSession:
    def __init__(self) -> None:
        self.statements: list[Select[tuple[object, ...]]] = []

    async def execute(self, statement: Select[tuple[object, ...]]) -> _ScalarResult:
        self.statements.append(statement)
        return _ScalarResult()


@pytest.mark.asyncio
async def test_repository_source_batch_query_is_scoped_and_row_locked() -> None:
    session = _CaptureSession()
    repository = _TestCaseGenerationRepository(session)  # type: ignore[arg-type]

    result = await repository.lock_source_batch(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert result is None
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "organization_id" in sql
    assert "project_id" in sql
    assert "FOR UPDATE OF test_point_generation_batches" in sql


@pytest.mark.asyncio
async def test_repository_point_query_locks_in_stable_uuid_order() -> None:
    session = _CaptureSession()
    repository = _TestCaseGenerationRepository(session)  # type: ignore[arg-type]

    result = await repository.lock_source_test_points(
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=uuid4(),
    )

    assert result == []
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "organization_id" in sql
    assert "project_id" in sql
    assert "ORDER BY test_points.id" in sql
    assert "FOR UPDATE OF test_points" in sql


def test_source_context_digest_uses_g6_canonical_json() -> None:
    snapshot = {
        "business_rules": [{"rule_id": "REQ-1", "rule_text": "Refunds are allowed."}],
        "analysis_id": str(uuid4()),
    }
    batch = SimpleNamespace(context_snapshot=snapshot, context_sha256=_sha256(snapshot))

    assert _TestCaseGenerationRepository.verify_source_context(batch) is True

    batch.context_snapshot = {**snapshot, "business_rules": []}
    assert _TestCaseGenerationRepository.verify_source_context(batch) is False
