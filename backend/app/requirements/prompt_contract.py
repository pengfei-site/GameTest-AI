from __future__ import annotations

from fastapi import HTTPException

from app.requirements.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
    prompt_output_schema_v1,
    prompt_version_metadata_v1,
)


def is_requirement_analysis_prompt_contract_compatible(
    *,
    template_text: str,
    variables_schema: dict[str, object],
    output_schema: dict[str, object],
) -> bool:
    """Return whether a stored PromptVersion matches the frozen RA 1.0 assets."""
    return (
        template_text == USER_PROMPT_TEMPLATE_V1
        and variables_schema == PROMPT_VARIABLES_SCHEMA_V1
        and output_schema == prompt_output_schema_v1()
    )


def validate_requirement_analysis_prompt_contract(
    *,
    template_text: str,
    variables_schema: dict[str, object],
    output_schema: dict[str, object],
) -> None:
    """Reject PromptVersions that do not match the canonical Requirement Analysis 1.0 assets."""
    if not is_requirement_analysis_prompt_contract_compatible(
        template_text=template_text,
        variables_schema=variables_schema,
        output_schema=output_schema,
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_MISMATCH",
                "message": (
                    "Requirement Analysis Prompt must match the canonical 1.0 "
                    "template, variables schema, and output schema"
                ),
            },
        )

    metadata = prompt_version_metadata_v1()
    if (
        metadata.get("contract_version") != "requirement-analysis-1.0"
        or metadata.get("prompt_contract_version")
        != REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1
        or metadata.get("schema_version") != "1.0"
        or metadata.get("system_prompt_version") != SYSTEM_PROMPT_VERSION_V1
        or metadata.get("user_prompt_version") != USER_PROMPT_VERSION_V1
        or not SYSTEM_PROMPT_V1.strip()
        or not USER_PROMPT_TEMPLATE_V1.strip()
    ):
        raise HTTPException(
            status_code=500,
            detail="The built-in Requirement Analysis 1.0 prompt assets are inconsistent",
        )
