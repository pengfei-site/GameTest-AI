from uuid import UUID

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
    other = RequirementAnalysisModule(
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=analysis_id,
        module_key="OTHER",
        module_name="其他模块",
        is_other=True,
    )
    if module_name and module_name != "其他模块":
        primary = RequirementAnalysisModule(
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            module_key="LEGACY_MAIN",
            module_name=module_name,
            is_other=False,
        )
        session.add_all([primary, other])
        await session.flush()
        return primary.id
    session.add(other)
    await session.flush()
    return other.id
