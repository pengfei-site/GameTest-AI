from __future__ import annotations

import hashlib
import json
from pathlib import Path


FIXTURE_DIR = (
    Path(__file__).parent
    / "fixtures"
    / "requirement_analysis_v1"
)
SAMPLE_TEXT = FIXTURE_DIR / "G4-SAMPLE-001-requirement.txt"
SAMPLE_CONTEXT = FIXTURE_DIR / "G4-SAMPLE-001-context.json"


def test_g4_sample_source_fixture_matches_frozen_identity_and_digest() -> None:
    manifest = json.loads(SAMPLE_CONTEXT.read_text(encoding="utf-8"))
    requirement_text = SAMPLE_TEXT.read_text(encoding="utf-8")

    assert manifest["sample_id"] == "G4-SAMPLE-001"
    assert manifest["source_title"] == "游戏功能策划案：每日签到系统 V5"
    assert manifest["source_sha256"] == (
        "81a2e53c8de37f781dfa75234412e57a32b456aef6825546e8e7d121b094df9a"
    )
    assert len(requirement_text) == manifest["extraction"]["extracted_text_chars"]
    assert hashlib.sha256(requirement_text.encode("utf-8")).hexdigest() == (
        manifest["extraction"]["extracted_text_sha256"]
    )


def test_g4_sample_context_uses_deterministic_test_source_identity() -> None:
    manifest = json.loads(SAMPLE_CONTEXT.read_text(encoding="utf-8"))

    assert manifest["frozen_test_source_ref"] == {
        "source_id": "G4-SAMPLE-001-REQUIREMENT",
        "source_name": "游戏功能策划案：每日签到系统 V5",
        "source_version": "1",
        "location": "document_version:G4-SAMPLE-001",
    }
    assert manifest["project_context_sources"] == []
    assert manifest["confirmed_clarifications"] == []
