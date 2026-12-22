from __future__ import annotations

import hashlib
from urllib.parse import urlsplit
from uuid import UUID

from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIModelConfig,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)


def provider_audit_snapshot(item: AIProviderConfig) -> dict[str, object]:
    base_url: str | None = None
    if item.base_url:
        parsed = urlsplit(item.base_url)
        if (
            parsed.scheme in {"http", "https"}
            and parsed.netloc
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        ):
            base_url = f"{parsed.scheme}://{parsed.netloc}"
    return {
        "display_name": item.display_name,
        "provider_catalog_id": str(item.provider_catalog_id),
        "status": item.status,
        "base_url": base_url,
        "credential_configured": bool(item.credential_secret_ref),
        "credential_revoked": item.credential_revoked_at is not None,
    }


def model_audit_snapshot(item: AIModelConfig) -> dict[str, object]:
    return {
        "model_code": item.model_code,
        "display_name": item.display_name,
        "provider_config_id": str(item.provider_config_id),
        "is_enabled": item.is_enabled,
    }


def prompt_template_audit_snapshot(item: PromptTemplate) -> dict[str, object]:
    return {
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "business_type": item.business_type,
        "is_enabled": item.is_enabled,
    }


def prompt_version_audit_snapshot(item: PromptVersion) -> dict[str, object]:
    return {
        "version_no": item.version_no,
        "content_sha256": hashlib.sha256(item.template_text.encode("utf-8")).hexdigest(),
        "change_summary": item.change_summary,
    }


def build_audit_event(
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    request_id: str | None,
    action: str,
    resource_type: str,
    resource_id: UUID,
    before_snapshot: dict[str, object] | None,
    after_snapshot: dict[str, object] | None,
    changed_fields: list[str],
) -> AIConfigurationAuditEvent:
    return AIConfigurationAuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        request_id=request_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before_snapshot=before_snapshot,
        after_snapshot=after_snapshot,
        changed_fields=sorted(set(changed_fields)),
        result="success",
    )
