from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.requirements.models import RequirementAnalysisModule


async def create_legacy_analysis_modules(
    session: AsyncSession,
    *,
    analysis_id: UUID,
    organization_id: UUID,
    project_id: UUID,
    legacy_module_name: object,
) -> UUID:
    """Keep the pre-G5 single-module writer compatible during the G5-A transition."""
    module_name = legacy_module_name.strip() if isinstance(legacy_module_name, str) else ""
    module_name = module_name[:200]
    other = await session.scalar(
        select(RequirementAnalysisModule).where(
            RequirementAnalysisModule.analysis_id == analysis_id,
            RequirementAnalysisModule.organization_id == organization_id,
            RequirementAnalysisModule.project_id == project_id,
            RequirementAnalysisModule.is_other.is_(True),
        )
    )
    if other is None:
        other = RequirementAnalysisModule(
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            module_key="OTHER",
            module_name="其他模块",
            is_other=True,
        )
        session.add(other)

    if module_name and module_name != "其他模块":
        primary = await session.scalar(
            select(RequirementAnalysisModule).where(
                RequirementAnalysisModule.analysis_id == analysis_id,
                RequirementAnalysisModule.organization_id == organization_id,
                RequirementAnalysisModule.project_id == project_id,
                RequirementAnalysisModule.module_key == "LEGACY_MAIN",
            )
        )
        if primary is None:
            primary = RequirementAnalysisModule(
                organization_id=organization_id,
                project_id=project_id,
                analysis_id=analysis_id,
                module_key="LEGACY_MAIN",
                module_name=module_name,
                is_other=False,
            )
            session.add(primary)
        await session.flush()
        return primary.id

    await session.flush()
    return other.id
