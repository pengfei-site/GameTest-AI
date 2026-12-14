from __future__ import annotations

import re

from fastapi import HTTPException

from app.test_points.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    SYSTEM_PROMPT_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
    prompt_version_metadata_v1,
)

_VARIABLE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
_REQUIRED_VARIABLES = frozenset(
    {
        "generation_profile",
        "batch_id",
        "analysis_id",
        "context_sha256",
        "options",
        "requirement_context",
    }
)


def _output_schema_version(output_schema: dict[str, object]) -> str:
    properties = output_schema.get("properties")
    if not isinstance(properties, dict) or "schema_version" not in properties:
        return "legacy"
    declaration = properties["schema_version"]
    if not isinstance(declaration, dict):
        raise HTTPException(
            status_code=422,
            detail="TestPoint prompt declares an invalid output schema version",
        )
    version = declaration.get("const")
    if version is None:
        enum_values = declaration.get("enum")
        if isinstance(enum_values, list) and len(enum_values) == 1:
            version = enum_values[0]
    if version != "1.0":
        raise HTTPException(
            status_code=422,
            detail="TestPoint prompt declares an unsupported or ambiguous output schema version",
        )
    return "1.0"


def is_generation_1_0_prompt(output_schema: dict[str, object]) -> bool:
    return _output_schema_version(output_schema) == "1.0"


def validate_test_point_prompt_contract(
    *,
    code: str,
    business_type: str,
    template_text: str,
    variables_schema: dict[str, object],
    output_schema: dict[str, object],
) -> None:
    """Validate the persisted registration contract for TestPoint Generation 1.0.

    Legacy prompts remain governed by their existing compatibility path.
    """
    if business_type != "test_point_generation":
        return

    schema_version = _output_schema_version(output_schema)
    if schema_version == "legacy":
        return

    if code.strip() == "default":
        raise HTTPException(
            status_code=422,
            detail=(
                "TestPoint Generation 1.0 must use an isolated generation_profile; "
                "the default profile is reserved for the existing execution path"
            ),
        )

    variables = set(_VARIABLE.findall(template_text))
    if "{{" in _VARIABLE.sub("", template_text) or "}}" in _VARIABLE.sub("", template_text):
        raise HTTPException(
            status_code=422,
            detail="TestPoint Generation 1.0 prompt contains an invalid variable expression",
        )
    if variables != _REQUIRED_VARIABLES:
        raise HTTPException(
            status_code=422,
            detail=(
                "TestPoint Generation 1.0 prompt variables must exactly match the "
                "six variables supported by the executor"
            ),
        )

    if variables_schema != PROMPT_VARIABLES_SCHEMA_V1:
        raise HTTPException(
            status_code=422,
            detail=(
                "TestPoint Generation 1.0 variables_schema does not match the "
                "executor variable contract"
            ),
        )

    if output_schema != prompt_output_schema_v1():
        raise HTTPException(
            status_code=422,
            detail="TestPoint Generation 1.0 output_schema does not match the canonical schema",
        )

    metadata = prompt_version_metadata_v1()
    if (
        metadata.get("schema_version") != "1.0"
        or not metadata.get("system_prompt_version")
        or not metadata.get("user_prompt_version")
        or not SYSTEM_PROMPT_V1.strip()
        or not USER_PROMPT_TEMPLATE_V1.strip()
    ):
        raise HTTPException(
            status_code=500,
            detail="The built-in TestPoint Generation 1.0 prompt assets are inconsistent",
        )
