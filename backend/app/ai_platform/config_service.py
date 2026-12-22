from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.audit_service import (
    build_audit_event,
    model_audit_snapshot,
    prompt_template_audit_snapshot,
    prompt_version_audit_snapshot,
    provider_audit_snapshot,
)
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import SecretStore


def provider_secret_aad(organization_id: UUID, provider_config_id: UUID) -> bytes:
    return (
        f"organization:{organization_id}:provider_config:{provider_config_id}:secret:credentials"
    ).encode()


class AIConfigurationService:
    AUDIT_WRITES_ENABLED = False
    PROVIDER_WRITES_ENABLED = False
    MODEL_WRITES_ENABLED = False
    PROMPT_WRITES_ENABLED = False

    def __init__(
        self,
        session: AsyncSession,
        secret_store: SecretStore | None = None,
        *,
        audit_writes_enabled: bool | None = None,
        provider_writes_enabled: bool | None = None,
        model_writes_enabled: bool | None = None,
        prompt_writes_enabled: bool | None = None,
    ) -> None:
        self.session = session
        self.secret_store = secret_store
        self.audit_writes_enabled = (
            self.AUDIT_WRITES_ENABLED if audit_writes_enabled is None else audit_writes_enabled
        )
        self.provider_writes_enabled = (
            self.PROVIDER_WRITES_ENABLED
            if provider_writes_enabled is None
            else provider_writes_enabled
        )
        self.model_writes_enabled = (
            self.MODEL_WRITES_ENABLED if model_writes_enabled is None else model_writes_enabled
        )
        self.prompt_writes_enabled = (
            self.PROMPT_WRITES_ENABLED if prompt_writes_enabled is None else prompt_writes_enabled
        )

    def _ensure_write_enabled(self, resource_type: str) -> None:
        resource_gates = {
            "provider": self.provider_writes_enabled,
            "model": self.model_writes_enabled,
            "prompt": self.prompt_writes_enabled,
        }
        if resource_type not in resource_gates:
            raise ValueError(f"Unknown AI configuration resource type: {resource_type}")
        if not self.audit_writes_enabled:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "AI_CONFIGURATION_AUDIT_UNAVAILABLE",
                    "message": "AI configuration audit is unavailable; writes are disabled",
                },
            )
        if not resource_gates[resource_type]:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "AI_CONFIGURATION_WRITES_DISABLED",
                    "resource_type": resource_type,
                    "message": f"AI configuration {resource_type} writes are disabled",
                },
            )

    async def _commit_with_audit(self, events: list[AIConfigurationAuditEvent]) -> None:
        try:
            await self.session.flush()
            self.session.add_all(events)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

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
        request_id: str | None = None,
        provider_catalog_id: UUID,
        display_name: str,
        base_url: str | None,
        credentials: dict[str, object],
    ) -> AIProviderConfig:
        self._ensure_write_enabled("provider")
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
            await self.session.flush()
            snapshot = provider_audit_snapshot(provider)
            event = build_audit_event(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                request_id=request_id,
                action="provider.created",
                resource_type="provider",
                resource_id=provider.id,
                before_snapshot=None,
                after_snapshot=snapshot,
                changed_fields=list(snapshot),
            )
            await self._commit_with_audit([event])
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
        actor_user_id: UUID,
        request_id: str | None = None,
        display_name: str | None = None,
        base_url: str | None = None,
        base_url_is_set: bool = False,
        status: str | None = None,
        credentials: dict[str, object] | None = None,
    ) -> AIProviderConfig:
        self._ensure_write_enabled("provider")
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
        before = provider_audit_snapshot(provider)
        before_base_url = provider.base_url
        credentials_replaced = credentials is not None
        replacement_envelope: str | None = None
        if credentials_replaced:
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
            replacement_envelope = secret_store.encrypt(
                serialized,
                associated_data=provider_secret_aad(organization_id, provider.id),
            )
        if display_name is not None:
            provider.display_name = display_name.strip()
        if base_url_is_set:
            if base_url is None:
                provider.base_url = None
            else:
                provider.base_url = base_url.strip() or None
        if status is not None:
            provider.status = status
        if replacement_envelope is not None:
            provider.credential_secret_ref = replacement_envelope
            provider.credential_revoked_at = None
            provider.credential_revoked_by = None
            provider.credential_revocation_reason = None
        after = provider_audit_snapshot(provider)
        events: list[AIConfigurationAuditEvent] = []
        general_fields = []
        if before["display_name"] != after["display_name"]:
            general_fields.append("display_name")
        if before_base_url != provider.base_url:
            general_fields.append("base_url")
        if general_fields:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="provider.updated",
                    resource_type="provider",
                    resource_id=provider.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=general_fields,
                )
            )
        if before["status"] != after["status"]:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="provider.disabled"
                    if after["status"] == "disabled"
                    else "provider.enabled",
                    resource_type="provider",
                    resource_id=provider.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=["status"],
                )
            )
        if credentials_replaced:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="provider.credentials.replaced",
                    resource_type="provider",
                    resource_id=provider.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=["credential_configured", "credential_revoked"],
                )
            )
        if not events:
            return provider
        try:
            await self._commit_with_audit(events)
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Provider configuration conflicts with existing data"
            ) from exc
        await self.session.refresh(provider)
        return provider

    async def revoke_provider_credentials(
        self,
        *,
        organization_id: UUID,
        provider_config_id: UUID,
        actor_user_id: UUID,
        request_id: str | None = None,
        reason: str | None = None,
    ) -> AIProviderConfig:
        self._ensure_write_enabled("provider")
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
            before = provider_audit_snapshot(provider)
            provider.credential_revoked_at = datetime.now(UTC)
            provider.credential_revoked_by = actor_user_id
            provider.credential_revocation_reason = reason.strip() if reason else None
            after = provider_audit_snapshot(provider)
            event = build_audit_event(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                request_id=request_id,
                action="provider.credentials.revoked",
                resource_type="provider",
                resource_id=provider.id,
                before_snapshot=before,
                after_snapshot=after,
                changed_fields=["credential_revoked"],
            )
            await self._commit_with_audit([event])
            await self.session.refresh(provider)
        return provider

    async def list_models(self, organization_id: UUID) -> list[AIModelConfig]:
        result = await self.session.execute(
            select(AIModelConfig)
            .where(AIModelConfig.organization_id == organization_id)
            .order_by(AIModelConfig.created_at.desc(), AIModelConfig.id)
        )
        return list(result.scalars())

    async def _require_model_provider_available(
        self, *, organization_id: UUID, provider_config_id: UUID
    ) -> AIProviderConfig:
        result = await self.session.execute(
            select(AIProviderConfig, AIProviderCatalog)
            .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
            .where(
                AIProviderConfig.id == provider_config_id,
                AIProviderConfig.organization_id == organization_id,
            )
            .with_for_update()
        )
        row = result.one_or_none()
        if row is None:
            raise HTTPException(status_code=422, detail="Provider configuration is unavailable")
        provider, catalog = row
        try:
            parsed_base_url = urlsplit(provider.base_url or "")
            _ = parsed_base_url.port
            base_url_is_valid = (
                parsed_base_url.scheme in {"http", "https"}
                and parsed_base_url.hostname is not None
                and not any(character.isspace() for character in parsed_base_url.netloc)
                and parsed_base_url.username is None
                and parsed_base_url.password is None
                and not parsed_base_url.query
                and not parsed_base_url.fragment
            )
        except ValueError:
            base_url_is_valid = False
        if (
            provider.status != "active"
            or not catalog.is_enabled
            or provider.credential_revoked_at is not None
            or not provider.credential_secret_ref.strip()
            or not base_url_is_valid
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Provider must be active with an enabled catalog, configured "
                    "credentials, and a base URL"
                ),
            )
        return provider

    async def create_model(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        request_id: str | None = None,
        provider_config_id: UUID,
        model_code: str,
        display_name: str,
        parameters: dict[str, object],
        capabilities: dict[str, object],
    ) -> AIModelConfig:
        self._ensure_write_enabled("model")
        await self._require_model_provider_available(
            organization_id=organization_id, provider_config_id=provider_config_id
        )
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
            await self.session.flush()
            snapshot = model_audit_snapshot(model)
            event = build_audit_event(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                request_id=request_id,
                action="model.created",
                resource_type="model",
                resource_id=model.id,
                before_snapshot=None,
                after_snapshot=snapshot,
                changed_fields=[*snapshot, "parameters", "capabilities"],
            )
            await self._commit_with_audit([event])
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
        actor_user_id: UUID,
        request_id: str | None = None,
        display_name: str | None = None,
        parameters: dict[str, object] | None = None,
        capabilities: dict[str, object] | None = None,
        is_enabled: bool | None = None,
    ) -> AIModelConfig:
        self._ensure_write_enabled("model")
        model = await self.session.scalar(
            select(AIModelConfig)
            .where(
                AIModelConfig.id == model_config_id,
                AIModelConfig.organization_id == organization_id,
            )
            .with_for_update()
        )
        if model is None:
            raise HTTPException(status_code=404, detail="Model configuration not found")
        if is_enabled is True and not model.is_enabled:
            await self._require_model_provider_available(
                organization_id=organization_id,
                provider_config_id=model.provider_config_id,
            )
        before = model_audit_snapshot(model)
        before_parameters = model.parameters
        before_capabilities = model.capabilities
        if display_name is not None:
            model.display_name = display_name.strip()
        if parameters is not None:
            model.parameters = parameters
        if capabilities is not None:
            model.capabilities = capabilities
        if is_enabled is not None:
            model.is_enabled = is_enabled
        after = model_audit_snapshot(model)
        general_fields = [key for key in ("display_name",) if before[key] != after[key]]
        # Parameter/capability changes are represented by field names only; raw JSON is excluded.
        if parameters is not None and parameters != before_parameters:
            general_fields.append("parameters")
        if capabilities is not None and capabilities != before_capabilities:
            general_fields.append("capabilities")
        events: list[AIConfigurationAuditEvent] = []
        if general_fields:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="model.updated",
                    resource_type="model",
                    resource_id=model.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=general_fields,
                )
            )
        if before["is_enabled"] != after["is_enabled"]:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="model.enabled" if after["is_enabled"] else "model.disabled",
                    resource_type="model",
                    resource_id=model.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=["is_enabled"],
                )
            )
        if not events:
            return model
        try:
            await self._commit_with_audit(events)
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Model configuration conflicts with existing data"
            ) from exc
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
        request_id: str | None = None,
        code: str,
        name: str,
        description: str | None,
        business_type: str,
        template_text: str,
        variables_schema: dict[str, object],
        output_schema: dict[str, object],
        change_summary: str | None,
    ) -> tuple[PromptTemplate, PromptVersion]:
        self._ensure_write_enabled("prompt")
        template = PromptTemplate(
            organization_id=organization_id,
            code=code.strip(),
            name=name.strip(),
            description=description,
            business_type=business_type,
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
            await self.session.flush()
            template_snapshot = prompt_template_audit_snapshot(template)
            version_snapshot = prompt_version_audit_snapshot(version)
            events = [
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="prompt_template.created",
                    resource_type="prompt_template",
                    resource_id=template.id,
                    before_snapshot=None,
                    after_snapshot=template_snapshot,
                    changed_fields=list(template_snapshot),
                ),
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="prompt_version.created",
                    resource_type="prompt_version",
                    resource_id=version.id,
                    before_snapshot=None,
                    after_snapshot=version_snapshot,
                    changed_fields=list(version_snapshot),
                ),
            ]
            await self._commit_with_audit(events)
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
        actor_user_id: UUID,
        request_id: str | None = None,
        name: str | None = None,
        description: str | None = None,
        description_is_set: bool | None = None,
        is_enabled: bool | None = None,
    ) -> PromptTemplate:
        self._ensure_write_enabled("prompt")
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
        before = prompt_template_audit_snapshot(template)
        before_description = template.description
        if description_is_set is None:
            description_is_set = description is not None
        if name is not None:
            template.name = name.strip()
        if description_is_set:
            template.description = description
        if is_enabled is not None:
            template.is_enabled = is_enabled
        after = prompt_template_audit_snapshot(template)
        general_fields = [key for key in ("name",) if before[key] != after[key]]
        if description_is_set and description != before_description:
            general_fields.append("description")
        events: list[AIConfigurationAuditEvent] = []
        if general_fields:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="prompt_template.updated",
                    resource_type="prompt_template",
                    resource_id=template.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=general_fields,
                )
            )
        if before["is_enabled"] != after["is_enabled"]:
            events.append(
                build_audit_event(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                    action="prompt_template.enabled"
                    if after["is_enabled"]
                    else "prompt_template.disabled",
                    resource_type="prompt_template",
                    resource_id=template.id,
                    before_snapshot=before,
                    after_snapshot=after,
                    changed_fields=["is_enabled"],
                )
            )
        if not events:
            return template
        await self._commit_with_audit(events)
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

    async def list_prompt_version_metadata(
        self, organization_id: UUID, prompt_template_id: UUID
    ) -> list[PromptVersion]:
        """List version rows for the selected organization-scoped template."""
        template = await self._prompt_template(organization_id, prompt_template_id)
        result = await self.session.execute(
            select(PromptVersion)
            .where(
                PromptVersion.prompt_template_id == template.id,
                PromptVersion.organization_id == template.organization_id,
            )
            .order_by(PromptVersion.version_no.desc())
        )
        return list(result.scalars())

    async def get_prompt_version(
        self, organization_id: UUID, prompt_template_id: UUID, version_id: UUID
    ) -> PromptVersion:
        """Read one immutable version without crossing template or organization scope."""
        template = await self._prompt_template(organization_id, prompt_template_id)
        version = await self.session.scalar(
            select(PromptVersion).where(
                PromptVersion.id == version_id,
                PromptVersion.prompt_template_id == template.id,
                PromptVersion.organization_id == template.organization_id,
            )
        )
        if version is None:
            raise HTTPException(status_code=404, detail="Prompt version not found")
        return version

    async def create_prompt_version(
        self,
        *,
        organization_id: UUID,
        prompt_template_id: UUID,
        actor_user_id: UUID,
        request_id: str | None = None,
        template_text: str,
        variables_schema: dict[str, object],
        output_schema: dict[str, object],
        change_summary: str | None,
    ) -> PromptVersion:
        self._ensure_write_enabled("prompt")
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
            await self.session.flush()
            snapshot = prompt_version_audit_snapshot(version)
            event = build_audit_event(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                request_id=request_id,
                action="prompt_version.created",
                resource_type="prompt_version",
                resource_id=version.id,
                before_snapshot=None,
                after_snapshot=snapshot,
                changed_fields=list(snapshot),
            )
            await self._commit_with_audit([event])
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
