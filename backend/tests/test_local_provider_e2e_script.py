from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "local_provider_e2e.py"
SPEC = importlib.util.spec_from_file_location("local_provider_e2e", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
LOCAL_E2E = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LOCAL_E2E)


class FakeAPI:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any] | None, tuple[int, ...]]] = []
        self.question_id = "11111111-1111-4111-8111-111111111111"
        self.event = {
            "id": "22222222-2222-4222-8222-222222222222",
            "action": "resolved",
            "revision_no": 1,
        }

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        expected: tuple[int, ...] = (200,),
    ) -> dict[str, Any]:
        self.calls.append((method, path, payload, expected))
        if path.endswith("/generation-readiness"):
            if method == "GET" and len(
                [call for call in self.calls if call[1] == path]
            ) == 1:
                return {
                    "data": {
                        "can_generate_test_points": False,
                        "clarification_revision": 0,
                        "blockers": [{"code": "UNRESOLVED_QUESTIONS"}],
                    }
                }
            return {
                "data": {
                    "can_generate_test_points": True,
                    "clarification_revision": 1,
                    "blockers": [],
                }
            }
        if path.endswith("/resolution-events") and method == "POST":
            if expected == (409,):
                return {"error": {"code": "CLARIFICATION_REVISION_CONFLICT"}}
            return {"data": self.event}
        if path.endswith("/events") and method == "GET":
            event_posts = [
                call
                for call in self.calls
                if call[0] == "POST" and call[1].endswith("/resolution-events")
                and call[3] == (201,)
            ]
            return {"data": [self.event] if event_posts else []}
        if path.endswith("/questions") and method == "GET":
            return {
                "data": [
                    {
                        "id": self.question_id,
                        "current_status": "confirmed",
                    }
                ]
            }
        raise AssertionError(f"Unexpected API request: {method} {path}")


def test_local_provider_script_verifies_real_clarification_api_flow() -> None:
    api = FakeAPI()
    question_id = LOCAL_E2E.verify_clarification_flow(
        api,
        "33333333-3333-4333-8333-333333333333",
        "44444444-4444-4444-8444-444444444444",
        [{"id": api.question_id}],
    )

    assert question_id == api.question_id
    stale_posts = [
        call for call in api.calls
        if call[0] == "POST" and call[3] == (409,)
    ]
    assert len(stale_posts) == 1
    assert stale_posts[0][2]["expected_clarification_revision"] == 0
    assert stale_posts[0][2]["action"] == "revised"


def test_local_provider_script_requires_the_disposable_question_fixture() -> None:
    with pytest.raises(RuntimeError, match="exactly one question"):
        LOCAL_E2E.verify_clarification_flow(
            FakeAPI(),
            "33333333-3333-4333-8333-333333333333",
            "44444444-4444-4444-8444-444444444444",
            [],
        )


def test_local_provider_script_checks_postgres_clarification_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queries: list[str] = []

    def fake_database_query(args: Any, sql: str) -> str:
        queries.append(sql)
        return "1"

    monkeypatch.setattr(LOCAL_E2E, "database_query", fake_database_query)
    LOCAL_E2E.check_clarification_database(
        object(),
        analysis_id="44444444-4444-4444-8444-444444444444",
        question_id="11111111-1111-4111-8111-111111111111",
    )

    assert len(queries) == 2
    assert "question_resolution_events" in queries[0]
    assert "requirement_analyses" in queries[1]
    assert "clarification_revision" in queries[1]
