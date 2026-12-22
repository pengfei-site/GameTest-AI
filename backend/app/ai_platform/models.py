from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base


class AIProviderCatalog(Base):
    __tablename__ = "ai_provider_catalog"
    __table_args__ = (
        CheckConstraint("length(code) > 0", name="code_nonempty"),
        CheckConstraint("length(adapter_key) > 0", name="adapter_key_nonempty"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    adapter_key: Mapped[str] = mapped_column(String(80), nullable=False)
    capabilities: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AIProviderConfig(Base):
    __tablename__ = "ai_provider_configs"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ai_provider_configs_scope"),
        ForeignKeyConstraint(
            ["provider_catalog_id"],
            ["ai_provider_catalog.id"],
            name="fk_ai_provider_configs_catalog",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_provider_configs_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_ai_provider_configs_created_by",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credential_revoked_by"],
            ["users.id"],
            name="fk_ai_provider_configs_credential_revoked_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('active', 'disabled', 'error')", name="status"),
        CheckConstraint(
            "btrim(credential_secret_ref) <> ''", name="credential_secret_ref_nonempty"
        ),
        Index("ix_ai_provider_configs_org_status", "organization_id", "status"),
        Index(
            "ix_ai_provider_configs_credential_revoked_at",
            "credential_revoked_at",
            postgresql_where=text("credential_revoked_at IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider_catalog_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text)
    # Stores an authenticated encrypted SecretStore envelope, never plaintext.
    credential_secret_ref: Mapped[str] = mapped_column(Text, nullable=False)
    credential_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    credential_revoked_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    credential_revocation_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AIModelConfig(Base):
    __tablename__ = "ai_model_configs"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ai_model_configs_scope"),
        UniqueConstraint(
            "organization_id",
            "provider_config_id",
            "model_code",
            name="uq_ai_model_configs_org_provider_model_code",
        ),
        ForeignKeyConstraint(
            ["provider_config_id", "organization_id"],
            ["ai_provider_configs.id", "ai_provider_configs.organization_id"],
            name="fk_ai_model_configs_provider_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("btrim(model_code) <> ''", name="model_code_nonempty"),
        CheckConstraint(
            "model_code = regexp_replace(model_code, '^[[:space:]]+|[[:space:]]+        CheckConstraint("btrim(display_name) <> ''", name="display_name_nonempty"),
        Index("ix_ai_model_configs_org_provider", "organization_id", "provider_config_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider_config_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    model_code: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    parameters: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    capabilities: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_prompt_templates_scope"),
        Index(
            "uq_prompt_templates_system_business_code",
            "business_type",
            "code",
            unique=True,
            postgresql_where=text("organization_id IS NULL"),
        ),
        Index(
            "uq_prompt_templates_org_business_code",
            "organization_id",
            "business_type",
            "code",
            unique=True,
            postgresql_where=text("organization_id IS NOT NULL"),
        ),
        CheckConstraint("btrim(code) <> ''", name="code_nonempty"),
        CheckConstraint(
            "business_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="business_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    business_type: Mapped[str] = mapped_column(String(60), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint(
            "prompt_template_id", "version_no", name="uq_prompt_versions_template_version"
        ),
        UniqueConstraint("id", "organization_id", name="uq_prompt_versions_scope"),
        ForeignKeyConstraint(
            ["prompt_template_id"],
            ["prompt_templates.id"],
            name="fk_prompt_versions_template",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["prompt_template_id", "organization_id"],
            ["prompt_templates.id", "prompt_templates.organization_id"],
            name="fk_prompt_versions_template_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_prompt_versions_created_by", ondelete="RESTRICT"
        ),
        CheckConstraint("version_no >= 1", name="version_positive"),
        CheckConstraint("btrim(template_text) <> ''", name="template_text_nonempty"),
        Index("ix_prompt_versions_template_created", "prompt_template_id", "version_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    prompt_template_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    template_text: Mapped[str] = mapped_column(Text, nullable=False)
    variables_schema: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    output_schema: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AITask(Base):
    __tablename__ = "ai_tasks"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ai_tasks_scope"),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_tasks_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_ai_tasks_project_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_ai_tasks_model_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_ai_tasks_created_by", ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_ai_tasks_prompt_version",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "task_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="task_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', "
            "'cancel_requested', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "progress_current >= 0 AND progress_total >= 0", name="progress_nonnegative"
        ),
        CheckConstraint("btrim(idempotency_key) <> ''", name="idempotency_key_nonempty"),
        CheckConstraint("btrim(business_type) <> ''", name="business_type_nonempty"),
        Index("ix_ai_tasks_org_status_created", "organization_id", "status", "created_at"),
        Index("ix_ai_tasks_status_created", "status", "created_at"),
        Index("ix_ai_tasks_available", "status", "available_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    task_type: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    business_type: Mapped[str] = mapped_column(String(60), nullable=False)
    business_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    model_config_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    prompt_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    progress_current: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    progress_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AITaskAttempt(Base):
    __tablename__ = "ai_task_attempts"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt_no", name="uq_ai_task_attempts_task_no"),
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint("status IN ('running', 'succeeded', 'failed', 'cancelled')", name="status"),
        Index("ix_ai_task_attempts_task_status", "task_id", "status"),
        Index("ix_ai_task_attempts_lease", "status", "lease_until"),
        Index(
            "uq_ai_task_attempts_one_running",
            "task_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="running")
    worker_id: Mapped[str | None] = mapped_column(String(120))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AITaskEvent(Base):
    __tablename__ = "ai_task_events"
    __table_args__ = (
        UniqueConstraint("task_id", "sequence_no", name="uq_ai_task_events_task_sequence"),
        CheckConstraint("sequence_no >= 1", name="sequence_positive"),
        Index("ix_ai_task_events_task_created", "task_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        UniqueConstraint("task_id", "event_type", name="uq_outbox_events_task_type"),
        ForeignKeyConstraint(
            ["task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_outbox_events_task_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'dispatching', 'dispatched', 'failed')", name="status"
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        Index("ix_outbox_events_dispatch", "status", "next_attempt_at"),
        Index("ix_outbox_events_lease", "status", "lease_until"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "endpoint_key",
            "idempotency_key",
            name="uq_idempotency_records_scope",
        ),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_idempotency_records_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_idempotency_records_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "length(request_hash) = 64 AND request_hash !~ '[^0-9a-f]'",
            name="request_hash_format",
        ),
        CheckConstraint(
            "response_status >= 100 AND response_status <= 599", name="response_status"
        ),
        Index("ix_idempotency_records_expires", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    endpoint_key: Mapped[str] = mapped_column(String(160), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AIWorkerHeartbeat(Base):
    __tablename__ = "ai_worker_heartbeats"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'stopped')", name="status"),
        Index("ix_ai_worker_heartbeats_last_seen", "last_seen_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    process_id: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIConfigurationAuditEvent(Base):
    __tablename__ = "ai_configuration_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_configuration_audit_events_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_ai_configuration_audit_events_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "resource_type IN ('provider', 'model', 'prompt_template', 'prompt_version')",
            name="resource_type",
        ),
        CheckConstraint(
            "action IN ("
            "'provider.created', 'provider.updated', 'provider.disabled', 'provider.enabled', "
            "'provider.credentials.replaced', 'provider.credentials.revoked', "
            "'model.created', 'model.updated', 'model.enabled', 'model.disabled', "
            "'prompt_template.created', 'prompt_template.updated', "
            "'prompt_template.enabled', 'prompt_template.disabled', "
            "'prompt_version.created')",
            name="action",
        ),
        CheckConstraint("result = 'success'", name="result"),
        CheckConstraint("jsonb_typeof(changed_fields) = 'array'", name="changed_fields_array"),
        CheckConstraint(
            "before_snapshot IS NULL OR jsonb_typeof(before_snapshot) = 'object'",
            name="before_snapshot_object",
        ),
        CheckConstraint(
            "after_snapshot IS NULL OR jsonb_typeof(after_snapshot) = 'object'",
            name="after_snapshot_object",
        ),
        Index(
            "ix_ai_configuration_audit_events_org_created",
            "organization_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_ai_configuration_audit_events_org_resource_created",
            "organization_id",
            "resource_type",
            "resource_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_ai_configuration_audit_events_org_actor_created",
            "organization_id",
            "actor_user_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    # None represents SQL NULL, not JSON null, to satisfy the snapshot shape constraints.
    before_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    after_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    changed_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    result: Mapped[str] = mapped_column(String(20), nullable=False, server_default="success")
    request_id: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
, '', 'g')",
            name="model_code_trimmed",
        ),
        CheckConstraint("btrim(display_name) <> ''", name="display_name_nonempty"),
        Index("ix_ai_model_configs_org_provider", "organization_id", "provider_config_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider_config_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    model_code: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    parameters: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    capabilities: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_prompt_templates_scope"),
        Index(
            "uq_prompt_templates_system_business_code",
            "business_type",
            "code",
            unique=True,
            postgresql_where=text("organization_id IS NULL"),
        ),
        Index(
            "uq_prompt_templates_org_business_code",
            "organization_id",
            "business_type",
            "code",
            unique=True,
            postgresql_where=text("organization_id IS NOT NULL"),
        ),
        CheckConstraint("btrim(code) <> ''", name="code_nonempty"),
        CheckConstraint(
            "business_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="business_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    business_type: Mapped[str] = mapped_column(String(60), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint(
            "prompt_template_id", "version_no", name="uq_prompt_versions_template_version"
        ),
        UniqueConstraint("id", "organization_id", name="uq_prompt_versions_scope"),
        ForeignKeyConstraint(
            ["prompt_template_id"],
            ["prompt_templates.id"],
            name="fk_prompt_versions_template",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["prompt_template_id", "organization_id"],
            ["prompt_templates.id", "prompt_templates.organization_id"],
            name="fk_prompt_versions_template_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_prompt_versions_created_by", ondelete="RESTRICT"
        ),
        CheckConstraint("version_no >= 1", name="version_positive"),
        CheckConstraint("btrim(template_text) <> ''", name="template_text_nonempty"),
        Index("ix_prompt_versions_template_created", "prompt_template_id", "version_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    prompt_template_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    template_text: Mapped[str] = mapped_column(Text, nullable=False)
    variables_schema: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    output_schema: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AITask(Base):
    __tablename__ = "ai_tasks"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ai_tasks_scope"),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_tasks_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_ai_tasks_project_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_ai_tasks_model_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_ai_tasks_created_by", ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_ai_tasks_prompt_version",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "task_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="task_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', "
            "'cancel_requested', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "progress_current >= 0 AND progress_total >= 0", name="progress_nonnegative"
        ),
        CheckConstraint("btrim(idempotency_key) <> ''", name="idempotency_key_nonempty"),
        CheckConstraint("btrim(business_type) <> ''", name="business_type_nonempty"),
        Index("ix_ai_tasks_org_status_created", "organization_id", "status", "created_at"),
        Index("ix_ai_tasks_status_created", "status", "created_at"),
        Index("ix_ai_tasks_available", "status", "available_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    task_type: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    business_type: Mapped[str] = mapped_column(String(60), nullable=False)
    business_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    model_config_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    prompt_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    progress_current: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    progress_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AITaskAttempt(Base):
    __tablename__ = "ai_task_attempts"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt_no", name="uq_ai_task_attempts_task_no"),
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint("status IN ('running', 'succeeded', 'failed', 'cancelled')", name="status"),
        Index("ix_ai_task_attempts_task_status", "task_id", "status"),
        Index("ix_ai_task_attempts_lease", "status", "lease_until"),
        Index(
            "uq_ai_task_attempts_one_running",
            "task_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="running")
    worker_id: Mapped[str | None] = mapped_column(String(120))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AITaskEvent(Base):
    __tablename__ = "ai_task_events"
    __table_args__ = (
        UniqueConstraint("task_id", "sequence_no", name="uq_ai_task_events_task_sequence"),
        CheckConstraint("sequence_no >= 1", name="sequence_positive"),
        Index("ix_ai_task_events_task_created", "task_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_tasks.id", ondelete="RESTRICT"), nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        UniqueConstraint("task_id", "event_type", name="uq_outbox_events_task_type"),
        ForeignKeyConstraint(
            ["task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_outbox_events_task_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'dispatching', 'dispatched', 'failed')", name="status"
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        Index("ix_outbox_events_dispatch", "status", "next_attempt_at"),
        Index("ix_outbox_events_lease", "status", "lease_until"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "endpoint_key",
            "idempotency_key",
            name="uq_idempotency_records_scope",
        ),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_idempotency_records_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_idempotency_records_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "length(request_hash) = 64 AND request_hash !~ '[^0-9a-f]'",
            name="request_hash_format",
        ),
        CheckConstraint(
            "response_status >= 100 AND response_status <= 599", name="response_status"
        ),
        Index("ix_idempotency_records_expires", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    endpoint_key: Mapped[str] = mapped_column(String(160), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AIWorkerHeartbeat(Base):
    __tablename__ = "ai_worker_heartbeats"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'stopped')", name="status"),
        Index("ix_ai_worker_heartbeats_last_seen", "last_seen_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    process_id: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIConfigurationAuditEvent(Base):
    __tablename__ = "ai_configuration_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_configuration_audit_events_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_ai_configuration_audit_events_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "resource_type IN ('provider', 'model', 'prompt_template', 'prompt_version')",
            name="resource_type",
        ),
        CheckConstraint(
            "action IN ("
            "'provider.created', 'provider.updated', 'provider.disabled', 'provider.enabled', "
            "'provider.credentials.replaced', 'provider.credentials.revoked', "
            "'model.created', 'model.updated', 'model.enabled', 'model.disabled', "
            "'prompt_template.created', 'prompt_template.updated', "
            "'prompt_template.enabled', 'prompt_template.disabled', "
            "'prompt_version.created')",
            name="action",
        ),
        CheckConstraint("result = 'success'", name="result"),
        CheckConstraint("jsonb_typeof(changed_fields) = 'array'", name="changed_fields_array"),
        CheckConstraint(
            "before_snapshot IS NULL OR jsonb_typeof(before_snapshot) = 'object'",
            name="before_snapshot_object",
        ),
        CheckConstraint(
            "after_snapshot IS NULL OR jsonb_typeof(after_snapshot) = 'object'",
            name="after_snapshot_object",
        ),
        Index(
            "ix_ai_configuration_audit_events_org_created",
            "organization_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_ai_configuration_audit_events_org_resource_created",
            "organization_id",
            "resource_type",
            "resource_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_ai_configuration_audit_events_org_actor_created",
            "organization_id",
            "actor_user_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    # None represents SQL NULL, not JSON null, to satisfy the snapshot shape constraints.
    before_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    after_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    changed_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    result: Mapped[str] = mapped_column(String(20), nullable=False, server_default="success")
    request_id: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
