from __future__ import annotations

from copy import deepcopy
from typing import cast

import pytest
from fastapi import HTTPException

from app.test_points.prompt_contract import validate_test_point_prompt_contract
from app.test_points.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
)


def _valid_contract() -> dict[str, object]:
    return {
        "code": "test_point_generation_1_0",
        "business_type": "test_point_generation",
        "template_text": USER_PROMPT_TEMPLATE_V1,
        "variables_schema": deepcopy(PROMPT_VARIABLES_SCHEMA_V1),
        "output_schema": prompt_output_schema_v1(),
    }


def _validate(contract: dict[str, object]) -> None:
    validate_test_point_prompt_contract(
        code=str(contract["code"]),
        business_type=str(contract["business_type"]),
        template_text=str(contract["template_text"]),
        variables_schema=cast(dict[str, object], contract["variables_schema"]),
        output_schema=cast(dict[str, object], contract["output_schema"]),
    )


def test_generation_1_0_prompt_contract_accepts_canonical_assets() -> None:
    _validate(_valid_contract())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("code", "default"),
        ("template_text", "Generate {{ unsupported_variable }}"),
        ("variables_schema", {"type": "object", "properties": {}}),
        ("output_schema", {"type": "object", "properties": {"schema_version": {"const": "2.0"}}}),
    ],
)
def test_generation_1_0_prompt_contract_rejects_mismatches(
    field: str, value: object
) -> None:
    contract = _valid_contract()
    contract[field] = value
    with pytest.raises(HTTPException) as error:
        _validate(contract)
    assert error.value.status_code == 422


def test_generation_1_0_prompt_contract_rejects_invalid_template_expression() -> None:
    contract = _valid_contract()
    contract["template_text"] = USER_PROMPT_TEMPLATE_V1 + "\n{{broken"
    with pytest.raises(HTTPException) as error:
        validate_test_point_prompt_contract(**contract)
    assert error.value.status_code == 422


def test_legacy_test_point_prompt_keeps_existing_registration_compatibility() -> None:
    validate_test_point_prompt_contract(
        code="default",
        business_type="test_point_generation",
        template_text="Legacy prompt {{ business_rules }}",
        variables_schema={"type": "object"},
        output_schema={"type": "object", "properties": {"module": {"type": "string"}}},
    )


def test_non_test_point_prompt_is_not_subject_to_generation_1_0_contract() -> None:
    validate_test_point_prompt_contract(
        code="default",
        business_type="requirement_analysis",
        template_text="Analyze {{ requirement }}",
        variables_schema={"type": "object"},
        output_schema={"type": "object"},
    )
