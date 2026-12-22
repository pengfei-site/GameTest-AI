from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import AIConfigurationAuditEvent

CURSOR_VERSION = 1


class InvalidAuditCursor(ValueError):
    """Raised when an audit pagination cursor is invalid or belongs to another query."""


@dataclass(frozen=True)
class AuditFilters:
    resource_type: str | None = None
    resource_id: UUID | None = None
    action: str | None = None
    actor_user_id: UUID | None = None
    from_time: datetime | None = None
    to_time: datetime | None = None


@dataclass(frozen=True)
class AuditCursor:
    created_at: datetime
    event_id: UUID


def _filter_fingerprint(organization_id: UUID, filters: AuditFilters) -> str:
    value = {
        "organization_id": str(organization_id),
        "resource_type": filters.resource_type,
        "resource_id": str(filters.resource_id) if filters.resource_id else None,
        "action": filters.action,
        "actor_user_id": str(filters.actor_user_id) if filters.actor_user_id else None,
        "from": filters.from_time.isoformat() if filters.from_time else None,
        "to": filters.to_time.isoformat() if filters.to_time else None,
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def encode_audit_cursor(
    *,
    organization_id: UUID,
    filters: AuditFilters,
    event: AIConfigurationAuditEvent,
    secret: str,
) -> str:
    payload = {
        "v": CURSOR_VERSION,
        "query": _filter_fingerprint(organization_id, filters),
        "created_at": event.created_at.isoformat(),
        "id": str(event.id),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    return ".".join(
        (
            base64.urlsafe_b64encode(raw).decode().rstrip("="),
            base64.urlsafe_b64encode(signature).decode().rstrip("="),
        )
    )


def decode_audit_cursor(
    cursor: str,
    *,
    organization_id: UUID,
    filters: AuditFilters,
    secret: str,
) -> AuditCursor:
    try:
        encoded_payload, encoded_signature = cursor.split(".", maxsplit=1)
        raw = base64.urlsafe_b64decode(encoded_payload + "=" * (-len(encoded_payload) % 4))
        signature = base64.urlsafe_b64decode(
            encoded_signature + "=" * (-len(encoded_signature) % 4)
        )
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature mismatch")
        payload = json.loads(raw)
        if (
            not isinstance(payload, dict)
            or set(payload) != {"v", "query", "created_at", "id"}
            or payload["v"] != CURSOR_VERSION
            or payload["query"] != _filter_fingerprint(organization_id, filters)
        ):
            raise ValueError("cursor query mismatch")
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise ValueError("cursor timestamp must be timezone-aware")
        event_id = UUID(payload["id"])
        return AuditCursor(created_at=created_at, event_id=event_id)
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise InvalidAuditCursor("Invalid or incompatible audit cursor") from exc


def build_audit_query(
    organization_id: UUID,
    filters: AuditFilters,
    cursor: AuditCursor | None = None,
) -> Select[AIConfigurationAuditEvent]:
    statement = select(AIConfigurationAuditEvent).where(
        AIConfigurationAuditEvent.organization_id == organization_id
    )
    if filters.resource_type is not None:
        statement = statement.where(
            AIConfigurationAuditEvent.resource_type == filters.resource_type
        )
    if filters.resource_id is not None:
        statement = statement.where(AIConfigurationAuditEvent.resource_id == filters.resource_id)
    if filters.action is not None:
        statement = statement.where(AIConfigurationAuditEvent.action == filters.action)
    if filters.actor_user_id is not None:
        statement = statement.where(
            AIConfigurationAuditEvent.actor_user_id == filters.actor_user_id
        )
    if filters.from_time is not None:
        statement = statement.where(AIConfigurationAuditEvent.created_at >= filters.from_time)
    if filters.to_time is not None:
        statement = statement.where(AIConfigurationAuditEvent.created_at <= filters.to_time)
    if cursor is not None:
        statement = statement.where(
            or_(
                AIConfigurationAuditEvent.created_at < cursor.created_at,
                and_(
                    AIConfigurationAuditEvent.created_at == cursor.created_at,
                    AIConfigurationAuditEvent.id < cursor.event_id,
                ),
            )
        )
    return statement.order_by(
        AIConfigurationAuditEvent.created_at.desc(), AIConfigurationAuditEvent.id.desc()
    )


async def list_audit_events(
    session: AsyncSession,
    *,
    organization_id: UUID,
    filters: AuditFilters,
    cursor: AuditCursor | None,
    limit: int,
) -> tuple[list[AIConfigurationAuditEvent], bool]:
    """Fetch one bounded page and report whether another page exists."""
    statement = build_audit_query(organization_id, filters, cursor).limit(limit + 1)
    rows = list((await session.scalars(statement)).all())
    has_more = len(rows) > limit
    return rows[:limit], has_more
