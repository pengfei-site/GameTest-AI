from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.requirements.models import RequirementAnalysisModule
from app.requirements.schemas import RequirementAnalysisPayload, RequirementModulePayload


async def ensure_other_analysis_module(
    session: AsyncSession,
    *,
    analysis_id: UUID,
    organization_id: UUID,
    project_id: UUID,
) -> RequirementAnalysisModule:
    other = await session.scalar(
        select(RequirementAnalysisModule).where(
            RequirementAnalysisModule.analysis_id == analysis_id,
            RequirementAnalysisModule.organization_id == organization_id,
            RequirementAnalysisModule.project_id == project_id,
            RequirementAnalysisModule.is_other.is_(True),
        )
    )
    if other is not None:
        return other

    other = RequirementAnalysisModule(
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=analysis_id,
        module_key="OTHER",
        module_name="其他模块",
        module_order=None,
        is_other=True,
    )
    session.add(other)
    await session.flush()
    return other


async def persist_analysis_modules(
    session: AsyncSession,
    *,
    analysis_id: UUID,
    organization_id: UUID,
    project_id: UUID,
    modules: list[RequirementModulePayload],
) -> dict[str, RequirementAnalysisModule]:
    other = await ensure_other_analysis_module(
        session,
        analysis_id=analysis_id,
        organization_id=organization_id,
        project_id=project_id,
    )
    records = {"OTHER": other}
    for module_order, module in enumerate(modules):
        if module.module_key == "OTHER":
            if other.module_order is None:
                other.module_order = module_order
            elif other.module_order != module_order:
                raise RuntimeError("Requirement module order is immutable once assigned")
            continue
        record = RequirementAnalysisModule(
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            module_key=module.module_key,
            module_name=module.module_name,
            module_order=module_order,
            is_other=False,
        )
        session.add(record)
        records[module.module_key] = record
    await session.flush()
    return records


def build_analysis_result_snapshot(
    payload: RequirementAnalysisPayload,
    module_records: dict[str, RequirementAnalysisModule],
) -> dict[str, object]:
    result = payload.model_dump(mode="json")
    result["modules"] = [
        {
            "module_id": str(module_records[module.module_key].id),
            "module_key": module.module_key,
            "module_name": module.module_name,
            "is_other": module.module_key == "OTHER",
        }
        for module in payload.modules
    ]
    business_rules = result.get("business_rules")
    if isinstance(business_rules, list):
        for rule in business_rules:
            if isinstance(rule, dict):
                rule["module_id"] = str(module_records[str(rule["module_key"])].id)
    return result
