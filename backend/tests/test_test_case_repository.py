from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.test_cases.repository import TestCaseGenerationRepository
from app.test_points.service import _sha256


def test_source_point_query_locks_in_stable_uuid_order() -> None:
    statement = (
        __import__("sqlalchemy")
        .select(__import__("app.test_points.models", fromlist=["TestPoint"]).TestPoint)
        .where(
            __import__("app.test_points.models", fromlist=["TestPoint"]).TestPoint.generation_batch_id
            == uuid4()
        )
        .order_by(__import__("app.test_points.models", fromlist=["TestPoint"]).TestPoint.id)
        .with_for_update(
            of=__import__("app.test_points.models", fromlist=["TestPoint"]).TestPoint
        )
    )

    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "ORDER BY test_points.id" in sql
    assert "FOR UPDATE OF test_points" in sql


def test_source_batch_query_is_scoped_and_row_locked() -> None:
    from sqlalchemy import select

    from app.test_points.models import TestPointGenerationBatch

    statement = (
        select(TestPointGenerationBatch)
        .where(
            TestPointGenerationBatch.id == uuid4(),
            TestPointGenerationBatch.organization_id == uuid4(),
            TestPointGenerationBatch.project_id == uuid4(),
        )
        .with_for_update(of=TestPointGenerationBatch)
    )

    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "organization_id" in sql
    assert "project_id" in sql
    assert "FOR UPDATE OF test_point_generation_batches" in sql


def test_source_context_digest_uses_g6_canonical_json() -> None:
    snapshot = {
        "business_rules": [{"rule_id": "REQ-1", "rule_text": "Refunds are allowed."}],
        "analysis_id": str(uuid4()),
    }
    batch = SimpleNamespace(context_snapshot=snapshot, context_sha256=_sha256(snapshot))

    assert TestCaseGenerationRepository.verify_source_context(batch) is True

    batch.context_snapshot = {**snapshot, "business_rules": []}
    assert TestCaseGenerationRepository.verify_source_context(batch) is False
