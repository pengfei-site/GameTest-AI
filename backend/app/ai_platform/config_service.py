from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import SecretStore
from app.requirements.prompt_contract import (
    validate_requirement_analysis_prompt_contract,
)
from app.test_points.prompt_contract import (
    is_generation_1_0_prompt,
    validate_test_point_prompt_contract,
)


def provider_secret_aad(organization_id: UUID, provider_config_id: UUID) -> bytes:
    return (
        f"organization:{organization_id}:provider_config:{provider_config_id}:secret:credentials"
    ).encode()


class AIConfigurationService:
    def __init__(self, session: AsyncSession, secret_store: SecretStore | None = None) -> None:
        self.session = session
        self.secret_store = secret_store

    async def list_provider_catalog(self) -> list[AIProviderCatalog]:
        result = await self.session.execute(
            select(AIProviderCatalog)
            .where(AIProviderCatalog.is_enabled.is_(True))
            .order_by(AIProviderCatalog.display_name, AIProviderCatalog.code)
        )
        return list(result.scalars())

    async def list_providers(self, organization_id: UUID) -> list[AIProviderConfig]:
        result = await self.session.execute(
            select(AIProviderConfig)
            .where(AIProviderConfig.organization_id == organization_id)
            .order_by(AIProviderConfig.created_at.desc(), AIProviderConfig.id)
        )
        return list(result.scalars())

    async def create_provider(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        provider_catalog_id: UUID,
        display_name: str,
        base_url: str | None,
        credentials: dict[str, object],
    ) -> AIProviderConfig:
        catalog = await self.session.get(AIProviderCatalog, provider_catalog_id)
        if catalog is None or not catalog.is_enabled:
            raise HTTPException(status_code=422, detail="Provider catalog entry is unavailable")
        if not credentials:
            raise HTTPException(status_code=422, detail="Provider credentials must not be empty")
        provider_id = uuid4()
        serialized = json.dumps(
            credentials, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if self.secret_store is None:
            raise HTTPException(status_code=503, detail="AI secret encryption is not configured")
        envelope = self.secret_store.encrypt(
            serialized,
            associated_data=provider_secret_aad(organization_id, provider_id),
        )
        provider = AIProviderConfig(
            id=provider_id,
            organization_id=organization_id,
            provider_catalog_id=provider_catalog_id,
            display_name=display_name.strip(),
            base_url=base_url.strip() if base_url else None,
            credential_secret_ref=envelope,
            created_by=actor_user_id,
        )
        self.session.add(provider)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Provider configuration conflicts with existing data"
            ) from exc
        await self.session.refresh(provider)
        return provider

    async def update_provider(
        self,
        *,
        organization_id: UUID,
        provider_config_id: UUID,
        display_name: str | None = None,
        base_url: str | None = None,
        status: str | None = None,
        credentials: dict[str, object] | None = None,
    ) -> AIProviderConfig:
        provider = await self.session.scalar(
            select(AIProviderConfig)
            .where(
                AIProviderConfig.id == provider_config_id,
                AIProviderConfig.organization_id == organization_id,
            )
            .with_for_update()
        )
        if provider is None:
            raise HTTPException(status_code=404, detail="Provider configuration not found")
        if display_name is not None:
            provider.display_name = display_name.strip()
        if base_url is not None:
            provider.base_url = base_url.strip() or None
        if status is not None:
            provider.status = status
        if credentials is not None:
            if not credentials:
                raise HTTPException(
                    status_code=422, detail="Provider credentials must not be empty"
                )
            serialized = json.dumps(
                credentials, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            secret_store = self.secret_store
            if secret_store is None:
                raise HTTPException(
                    status_code=503, detail="AI secret encryption is not configured"
                )
            provider.credential_secret_ref = secret_store.encrypt(
                serialized,
                associated_data=provider_secret_aad(organization_id, provider.id),
            )
            provider.credential_revoked_at = None
            provider.credential_revoked_by = None
            provider.credential_revocation_reason = None
        await self.session.commit()
        await self.session.refresh(provider)
        return provider

    async def revoke_provider_credentials(
        self,
        *,
        organization_id: UUID,
        provider_config_id: UUID,
        actor_user_id: UUID,
        reason: str | None = None,
    ) -> AIProviderConfig:
        provider = await self.session.scalar(
            select(AIProviderConfig)
            .where(
                AIProviderConfig.id == provider_config_id,
                AIProviderConfig.organization_id == organization_id,
            )
            .with_for_update()
        )
        if provider is None:
            raise HTTPException(status_code=404, detail="Provider configuration not found")
        if provider.credential_revoked_at is None:
            provider.credential_revoked_at = datetime.now(UTC)
            provider.credential_revoked_by = actor_user_id
            provider.credential_revocation_reason = reason.strip() if reason else None
            await self.session.commit()
            await self.session.refresh(provider)
        return provider

    async def list_models(self, organization_id: UUID) -> list[AIModelConfig]:
        result = await self.session.execute(
            select(AIModelConfig)
            .where(AIModelConfig.organization_id == organization_id)
            .order_by(AIModelConfig.created_at.desc(), AIModelConfig.id)
        )
        return list(result.scalars())

    async def create_model(
        self,
        *,
        organization_id: UUID,
        provider_config_id: UUID,
        model_code: str,
        display_name: str,
        parameters: dict[str, object],
        capabilities: dict[str, object],
    ) -> AIModelConfig:
        provider = await self.session.scalar(
            select(AIProviderConfig).where(
                AIProviderConfig.id == provider_config_id,
                AIProviderConfig.organization_id == organization_id,
                AIProviderConfig.status == "active",
            )
        )
        if provider is None:
            raise HTTPException(status_code=422, detail="Active provider configuration not found")
        model = AIModelConfig(
            organization_id=organization_id,
            provider_config_id=provider_config_id,
            model_code=model_code.strip(),
            display_name=display_name.strip(),
            parameters=parameters,
            capabilities=capabilities,
        )
        self.session.add(model)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Model configuration conflicts with existing data"
            ) from exc
        await self.session.refresh(model)
        return model

    async def update_model(
        self,
        *,
        organization_id: UUID,
        model_config_id: UUID,
        display_name: str | None = None,
        parameters: dict[str, object] | None = None,
        capabilities: dict[str, object] | None = None,
        is_enabled: bool | None = None,
    ) -> AIModelConfig:
        model = await self.session.scalar(
            select(AIModelConfig).where(
                AIModelConfig.id == model_config_id,
                AIModelConfig.organization_id == organization_id,
            )
        )
        if model is None:
            raise HTTPException(status_code=404, detail="Model configuration not found")
        if display_name is not None:
            model.display_name = display_name.strip()
        if parameters is not None:
            model.parameters = parameters
        if capabilities is not None:
            model.capabilities = capabilities
        if is_enabled is not None:
            model.is_enabled = is_enabled
        await self.session.commit()
        await self.session.refresh(model)
        return model

    async def list_prompts(self, organization_id: UUID) -> list[PromptTemplate]:
        result = await self.session.execute(
            select(PromptTemplate)
            .where(
                (PromptTemplate.organization_id == organization_id)
                | PromptTemplate.organization_id.is_(None)
            )
            .order_by(PromptTemplate.organization_id.is_(None).desc(), PromptTemplate.name)
        )
        return list(result.scalars())

    async def create_prompt(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        code: str,
        name: str,
        description: str | None,
        business_type: str,
        template_text: str,
        variables_schema: dict[str, object],
        output_schema: dict[str, object],
        change_summary: str | None,
    ) -> tuple[PromptTemplate, PromptVersion]:
        if business_type == "requirement_analysis":
            validate_requirement_analysis_prompt_contract(
                template_text=template_text,
                variables_schema=variables_schema,
                output_schema=output_schema,
            )
        validate_test_point_prompt_contract(
            code=code,
            business_type=business_type,
            template_text=template_text,
            variables_schema=variables_schema,
            output_schema=output_schema,
        )
        template = PromptTemplate(
            organization_id=organization_id,
            code=code.strip(),
            name=name.strip(),
            description=description,
            business_type=business_type,
            is_enabled=not is_generation_1_0_prompt(output_schema)
            if business_type == "test_point_generation"
            else True,
        )
        self.session.add(template)
        try:
            await self.session.flush()
            version = PromptVersion(
                organization_id=organization_id,
                prompt_template_id=template.id,
                version_no=1,
                template_text=template_text,
                variables_schema=variables_schema,
                output_schema=output_schema,
                change_summary=change_summary,
                created_by=actor_user_id,
            )
            self.session.add(version)
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Prompt code already exists in this organization"
            ) from exc
        await self.session.refresh(template)
        await self.session.refresh(version)
        return template, version

    async def update_prompt_template(
        self,
        *,
        organization_id: UUID,
        prompt_template_id: UUID,
        name: str | None = None,
        description: str | None = None,
        is_enabled: bool | None = None,
    ) -> PromptTemplate:
        template = await self.session.scalar(
            select(PromptTemplate)
            .where(
                PromptTemplate.id == prompt_template_id,
                PromptTemplate.organization_id == organization_id,
            )
            .with_for_update()
        )
        if template is None:
            raise HTTPException(status_code=404, detail="Organization prompt template not found")
        if name is not None:
            template.name = name.strip()
        if description is not None:
            template.description = description
        if is_enabled is not None:
            template.is_enabled = is_enabled
        await self.session.commit()
        await self.session.refresh(template)
        return template

    async def list_prompt_versions(
        self, organization_id: UUID, prompt_template_id: UUID
    ) -> list[PromptVersion]:
        template = await self._prompt_template(organization_id, prompt_template_id)
        result = await self.session.execute(
            select(PromptVersion)
            .where(PromptVersion.prompt_template_id == template.id)
            .order_by(PromptVersion.version_no.desc())
        )
        return list(result.scalars())

    async def create_prompt_version(
        self,
        *,
        organization_id: UUID,
        prompt_template_id: UUID,
        actor_user_id: UUID,
        template_text: str,
        variables_schema: dict[str, object],
        output_schema: dict[str, object],
        change_summary: str | None,
    ) -> PromptVersion:
        template = await self.session.scalar(
            select(PromptTemplate)
            .where(
                PromptTemplate.id == prompt_template_id,
                PromptTemplate.organization_id == organization_id,
            )
            .with_for_update()
        )
        if template is None:
            raise HTTPException(status_code=404, detail="Organization prompt template not found")
        if template.business_type == "requirement_analysis":
            validate_requirement_analysis_prompt_contract(
                template_text=template_text,
                variables_schema=variables_schema,
                output_schema=output_schema,
            )
        validate_test_point_prompt_contract(
            code=template.code,
            business_type=template.business_type,
            template_text=template_text,
            variables_schema=variables_schema,
            output_schema=output_schema,
        )
        latest = await self.session.scalar(
            select(func.max(PromptVersion.version_no)).where(
                PromptVersion.prompt_template_id == prompt_template_id
            )
        )
        version = PromptVersion(
            organization_id=organization_id,
            prompt_template_id=prompt_template_id,
            version_no=int(latest or 0) + 1,
            template_text=template_text,
            variables_schema=variables_schema,
            output_schema=output_schema,
            change_summary=change_summary,
            created_by=actor_user_id,
        )
        self.session.add(version)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Prompt version could not be created"
            ) from exc
        await self.session.refresh(version)
        return version

    async def _prompt_template(
        self, organization_id: UUID, prompt_template_id: UUID
    ) -> PromptTemplate:
        template = await self.session.scalar(
            select(PromptTemplate).where(
                PromptTemplate.id == prompt_template_id,
                (PromptTemplate.organization_id == organization_id)
                | PromptTemplate.organization_id.is_(None),
            )
        )
        if template is None:
            raise HTTPException(status_code=404, detail="Prompt template not found")
        return template
