from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.audit_query_service import (
    AuditFilters,
    InvalidAuditCursor,
    decode_audit_cursor,
    encode_audit_cursor,
    list_audit_events,
)
from app.ai_platform.config_service import AIConfigurationService
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import SecretStoreError, create_secret_store
from app.api.identity import (
    AuthenticatedPrincipal,
    get_current_principal,
    require_org_permission,
)
from app.core.config import Settings, get_settings
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session

router = APIRouter(tags=["AI Configuration"])


def _validate_base_url(value: str | None) -> str | None:
    if value is None:
        return None
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url must be an absolute HTTP or HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("base_url must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain query parameters or fragments")
    return value.rstrip("/")


def _validate_provider_credentials(value: dict[str, object]) -> dict[str, object]:
    api_key = value.get("api_key")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("credentials.api_key must be a non-empty string")
    return value


class ProviderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider_catalog_id: UUID
    display_name: str = Field(min_length=1, max_length=120)
    base_url: str | None = Field(default=None, max_length=2048)
    credentials: dict[str, object] = Field(min_length=1)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str | None) -> str | None:
        return _validate_base_url(value)

    @field_validator("credentials")
    @classmethod
    def validate_credentials(cls, value: dict[str, object]) -> dict[str, object]:
        return _validate_provider_credentials(value)


class ProviderUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    base_url: str | None = Field(default=None, max_length=2048)
    status: Literal["active", "disabled"] | None = None
    credentials: dict[str, object] | None = None

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str | None) -> str | None:
        return _validate_base_url(value)

    @field_validator("credentials")
    @classmethod
    def validate_credentials(cls, value: dict[str, object] | None) -> dict[str, object] | None:
        if value is None:
            return None
        return _validate_provider_credentials(value)


class ProviderCredentialRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str | None = Field(default=None, max_length=500)


class ModelCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider_config_id: UUID
    model_code: str = Field(min_length=1, max_length=160)
    display_name: str = Field(min_length=1, max_length=120)
    parameters: dict[str, object] = Field(default_factory=dict)
    capabilities: dict[str, object] = Field(default_factory=dict)


class ModelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    parameters: dict[str, object] | None = None
    capabilities: dict[str, object] | None = None
    is_enabled: bool | None = None


class PromptCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    business_type: Literal[
        "requirement_analysis", "test_point_generation", "test_case_generation", "validation"
    ]
    template_text: str = Field(min_length=1)
    variables_schema: dict[str, object] = Field(default_factory=dict)
    output_schema: dict[str, object] = Field(default_factory=dict)
    change_summary: str | None = None


class PromptTemplateUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    is_enabled: bool | None = None


class PromptVersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    template_text: str = Field(min_length=1)
    variables_schema: dict[str, object] = Field(default_factory=dict)
    output_schema: dict[str, object] = Field(default_factory=dict)
    change_summary: str | None = None


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _catalog(item: AIProviderCatalog) -> dict[str, object]:
    return {
        "id": item.id,
        "code": item.code,
        "display_name": item.display_name,
        "adapter_key": item.adapter_key,
        "capabilities": item.capabilities,
        "is_enabled": item.is_enabled,
    }


def _provider(item: AIProviderConfig) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "provider_catalog_id": item.provider_catalog_id,
        "display_name": item.display_name,
        "base_url": item.base_url,
        "status": item.status,
        "credential_configured": bool(item.credential_secret_ref),
        "credential_revoked_at": item.credential_revoked_at,
        "created_by": item.created_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _model(item: AIModelConfig) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "provider_config_id": item.provider_config_id,
        "model_code": item.model_code,
        "display_name": item.display_name,
        "parameters": item.parameters,
        "capabilities": item.capabilities,
        "is_enabled": item.is_enabled,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _prompt(item: PromptTemplate) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "business_type": item.business_type,
        "is_enabled": item.is_enabled,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _version(item: PromptVersion) -> dict[str, object]:
    return {
        "id": item.id,
        "prompt_template_id": item.prompt_template_id,
        "version_no": item.version_no,
        "template_text": item.template_text,
        "variables_schema": item.variables_schema,
        "output_schema": item.output_schema,
        "change_summary": item.change_summary,
        "created_by": item.created_by,
        "created_at": item.created_at,
    }


def _version_metadata(item: PromptVersion) -> dict[str, object]:
    return {
        "id": item.id,
        "prompt_template_id": item.prompt_template_id,
        "version_no": item.version_no,
        "content_sha256": sha256(item.template_text.encode("utf-8")).hexdigest(),
        "change_summary": item.change_summary,
        "created_by": item.created_by,
        "created_at": item.created_at,
    }


def _service(
    session: AsyncSession,
    settings: Settings,
    *,
    require_secret_store: bool = False,
) -> AIConfigurationService:
    if settings.ai_secret_encryption_key is None:
        if require_secret_store:
            raise HTTPException(status_code=503, detail="AI secret encryption is not configured")
        return AIConfigurationService(
            session,
            audit_writes_enabled=settings.ai_configuration_audit_writes_enabled,
            provider_writes_enabled=settings.ai_configuration_provider_writes_enabled,
            model_writes_enabled=settings.ai_configuration_model_writes_enabled,
            prompt_writes_enabled=settings.ai_configuration_prompt_writes_enabled,
        )
    try:
        return AIConfigurationService(
            session,
            create_secret_store(settings),
            audit_writes_enabled=settings.ai_configuration_audit_writes_enabled,
            provider_writes_enabled=settings.ai_configuration_provider_writes_enabled,
            model_writes_enabled=settings.ai_configuration_model_writes_enabled,
            prompt_writes_enabled=settings.ai_configuration_prompt_writes_enabled,
        )
    except SecretStoreError as exc:
        raise HTTPException(
            status_code=503, detail="AI secret encryption is not configured"
        ) from exc


@router.get("/ai/providers/catalog")
async def list_provider_catalog(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    return {
        "data": [_catalog(item) for item in await service.list_provider_catalog()],
        "meta": _meta(request),
    }


@router.get("/organizations/{org_id}/ai/providers")
async def list_providers(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    rows = await service.list_providers(org_id)
    return {"data": [_provider(item) for item in rows], "meta": _meta(request)}


@router.get("/organizations/{org_id}/ai/configuration-capabilities")
async def get_configuration_capabilities(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    """Return effective write capabilities for the current organization member."""
    permissions = await IdentityRepository(session).permissions_for_organization(
        principal.user.id, org_id
    )
    if permissions is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    _, permission_codes = permissions
    can_manage = "ai_config.manage" in permission_codes
    return {
        "data": {
            "organization_id": org_id,
            "can_read": "ai_config.read" in permission_codes,
            "provider": can_manage
            and settings.ai_configuration_audit_writes_enabled
            and settings.ai_configuration_provider_writes_enabled,
            "model": can_manage
            and settings.ai_configuration_audit_writes_enabled
            and settings.ai_configuration_model_writes_enabled,
            "prompt": can_manage
            and settings.ai_configuration_audit_writes_enabled
            and settings.ai_configuration_prompt_writes_enabled,
        },
        "meta": _meta(request),
    }


@router.post("/organizations/{org_id}/ai/providers", status_code=201)
async def create_provider(
    org_id: Annotated[UUID, Path()],
    payload: ProviderCreateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings, require_secret_store=True)
    item = await service.create_provider(
        organization_id=org_id,
        actor_user_id=principal.user.id,
        provider_catalog_id=payload.provider_catalog_id,
        display_name=payload.display_name,
        base_url=payload.base_url,
        credentials=payload.credentials,
        request_id=getattr(request.state, "request_id", None),
    )
    return {"data": _provider(item), "meta": _meta(request)}


@router.patch("/organizations/{org_id}/ai/providers/{provider_config_id}")
async def update_provider(
    org_id: Annotated[UUID, Path()],
    provider_config_id: Annotated[UUID, Path()],
    payload: ProviderUpdateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings, require_secret_store=payload.credentials is not None)
    item = await service.update_provider(
        organization_id=org_id,
        provider_config_id=provider_config_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        display_name=payload.display_name,
        base_url=payload.base_url,
        base_url_is_set="base_url" in payload.model_fields_set,
        status=payload.status,
        credentials=payload.credentials,
    )
    return {"data": _provider(item), "meta": _meta(request)}


@router.post("/organizations/{org_id}/ai/providers/{provider_config_id}/credentials/revoke")
async def revoke_provider_credentials(
    org_id: Annotated[UUID, Path()],
    provider_config_id: Annotated[UUID, Path()],
    payload: ProviderCredentialRevokeRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    item = await service.revoke_provider_credentials(
        organization_id=org_id,
        provider_config_id=provider_config_id,
        actor_user_id=principal.user.id,
        reason=payload.reason,
        request_id=getattr(request.state, "request_id", None),
    )
    return {
        "data": {
            **_provider(item),
            "credential_revoked_at": item.credential_revoked_at,
            "credential_revoked_by": item.credential_revoked_by,
            "credential_revocation_reason": item.credential_revocation_reason,
        },
        "meta": _meta(request),
    }


@router.get("/organizations/{org_id}/ai/models")
async def list_models(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    rows = await service.list_models(org_id)
    return {"data": [_model(item) for item in rows], "meta": _meta(request)}


@router.post("/organizations/{org_id}/ai/models", status_code=201)
async def create_model(
    org_id: Annotated[UUID, Path()],
    payload: ModelCreateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    item = await service.create_model(
        organization_id=org_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        provider_config_id=payload.provider_config_id,
        model_code=payload.model_code,
        display_name=payload.display_name,
        parameters=payload.parameters,
        capabilities=payload.capabilities,
    )
    return {"data": _model(item), "meta": _meta(request)}


@router.patch("/organizations/{org_id}/ai/models/{model_config_id}")
async def update_model(
    org_id: Annotated[UUID, Path()],
    model_config_id: Annotated[UUID, Path()],
    payload: ModelUpdateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    item = await service.update_model(
        organization_id=org_id,
        model_config_id=model_config_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        display_name=payload.display_name,
        parameters=payload.parameters,
        capabilities=payload.capabilities,
        is_enabled=payload.is_enabled,
    )
    return {"data": _model(item), "meta": _meta(request)}


@router.get("/organizations/{org_id}/prompts")
async def list_prompts(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    rows = await service.list_prompts(org_id)
    return {"data": [_prompt(item) for item in rows], "meta": _meta(request)}


@router.post("/organizations/{org_id}/prompts", status_code=201)
async def create_prompt(
    org_id: Annotated[UUID, Path()],
    payload: PromptCreateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    template, version = await service.create_prompt(
        organization_id=org_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        code=payload.code,
        name=payload.name,
        description=payload.description,
        business_type=payload.business_type,
        template_text=payload.template_text,
        variables_schema=payload.variables_schema,
        output_schema=payload.output_schema,
        change_summary=payload.change_summary,
    )
    return {
        "data": {"template": _prompt(template), "initial_version": _version(version)},
        "meta": _meta(request),
    }


@router.patch("/organizations/{org_id}/prompts/{prompt_template_id}")
async def update_prompt_template(
    org_id: Annotated[UUID, Path()],
    prompt_template_id: Annotated[UUID, Path()],
    payload: PromptTemplateUpdateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    item = await service.update_prompt_template(
        organization_id=org_id,
        prompt_template_id=prompt_template_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        name=payload.name,
        description=payload.description,
        description_is_set="description" in payload.model_fields_set,
        is_enabled=payload.is_enabled,
    )
    return {"data": _prompt(item), "meta": _meta(request)}


@router.get("/organizations/{org_id}/prompts/{prompt_template_id}/versions/metadata")
async def list_prompt_version_metadata(
    org_id: Annotated[UUID, Path()],
    prompt_template_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    """Return version metadata only; prompt content is loaded on explicit detail requests."""
    service = _service(session, settings)
    rows = await service.list_prompt_version_metadata(org_id, prompt_template_id)
    return {"data": [_version_metadata(item) for item in rows], "meta": _meta(request)}


@router.get("/organizations/{org_id}/prompts/{prompt_template_id}/versions/{version_id}")
async def get_prompt_version(
    org_id: Annotated[UUID, Path()],
    prompt_template_id: Annotated[UUID, Path()],
    version_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    """Return one immutable prompt version after validating organization and template scope."""
    service = _service(session, settings)
    item = await service.get_prompt_version(org_id, prompt_template_id, version_id)
    return {"data": _version(item), "meta": _meta(request)}


@router.get("/organizations/{org_id}/prompts/{prompt_template_id}/versions")
async def list_prompt_versions(
    org_id: Annotated[UUID, Path()],
    prompt_template_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    rows = await service.list_prompt_versions(org_id, prompt_template_id)
    return {"data": [_version(item) for item in rows], "meta": _meta(request)}


@router.post("/organizations/{org_id}/prompts/{prompt_template_id}/versions", status_code=201)
async def create_prompt_version(
    org_id: Annotated[UUID, Path()],
    prompt_template_id: Annotated[UUID, Path()],
    payload: PromptVersionCreateRequest,
    request: Request,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_org_permission("ai_config.manage"))
    ],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    service = _service(session, settings)
    item = await service.create_prompt_version(
        organization_id=org_id,
        prompt_template_id=prompt_template_id,
        actor_user_id=principal.user.id,
        request_id=getattr(request.state, "request_id", None),
        template_text=payload.template_text,
        variables_schema=payload.variables_schema,
        output_schema=payload.output_schema,
        change_summary=payload.change_summary,
    )
    return {"data": _version(item), "meta": _meta(request)}


AUDIT_ACTIONS = Literal[
    "provider.created",
    "provider.updated",
    "provider.disabled",
    "provider.enabled",
    "provider.credentials.replaced",
    "provider.credentials.revoked",
    "model.created",
    "model.updated",
    "model.enabled",
    "model.disabled",
    "prompt_template.created",
    "prompt_template.updated",
    "prompt_template.enabled",
    "prompt_template.disabled",
    "prompt_version.created",
]
AUDIT_RESOURCE_TYPES = Literal["provider", "model", "prompt_template", "prompt_version"]


def _audit_event(item: AIConfigurationAuditEvent) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "actor_user_id": item.actor_user_id,
        "action": item.action,
        "resource_type": item.resource_type,
        "resource_id": item.resource_id,
        "before_snapshot": item.before_snapshot,
        "after_snapshot": item.after_snapshot,
        "changed_fields": item.changed_fields,
        "result": item.result,
        "request_id": item.request_id,
        "created_at": item.created_at,
    }


@router.get("/organizations/{org_id}/ai/configuration-audit")
async def list_configuration_audit(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_config.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    resource_type: Annotated[AUDIT_RESOURCE_TYPES | None, Query()] = None,
    resource_id: Annotated[UUID | None, Query()] = None,
    action: Annotated[AUDIT_ACTIONS | None, Query()] = None,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, object]:
    """Return organization-scoped audit events with stable keyset pagination."""
    if from_time is not None and (from_time.tzinfo is None or from_time.utcoffset() is None):
        raise HTTPException(status_code=400, detail="from must include a timezone")
    if to_time is not None and (to_time.tzinfo is None or to_time.utcoffset() is None):
        raise HTTPException(status_code=400, detail="to must include a timezone")
    if from_time is not None and to_time is not None and from_time > to_time:
        raise HTTPException(status_code=400, detail="from must not be later than to")

    filters = AuditFilters(
        resource_type=resource_type,
        resource_id=resource_id,
        action=action,
        actor_user_id=actor_user_id,
        from_time=from_time,
        to_time=to_time,
    )
    decoded_cursor = None
    if cursor is not None:
        try:
            decoded_cursor = decode_audit_cursor(
                cursor,
                organization_id=org_id,
                filters=filters,
                secret=settings.auth_jwt_secret.get_secret_value(),
            )
        except InvalidAuditCursor as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    rows, has_more = await list_audit_events(
        session,
        organization_id=org_id,
        filters=filters,
        cursor=decoded_cursor,
        limit=limit,
    )
    next_cursor = (
        encode_audit_cursor(
            organization_id=org_id,
            filters=filters,
            event=rows[-1],
            secret=settings.auth_jwt_secret.get_secret_value(),
        )
        if has_more and rows
        else None
    )
    return {
        "data": [_audit_event(item) for item in rows],
        "next_cursor": next_cursor,
        "meta": _meta(request),
    }
