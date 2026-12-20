from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WorkbenchProjectSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    organization_id: UUID
    name: str
    key: str
    description: str | None
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime


class WorkbenchLatestBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    batch_no: int = Field(ge=1)
    status: Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]
    created_at: datetime
    finished_at: datetime | None


class WorkbenchRequirementsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    document_count: int | None = Field(default=None, ge=0)
    documents_without_version_count: int | None = Field(default=None, ge=0)
    latest_version_parse_status_counts: dict[str, int] | None = None
    current_analysis_status_counts: dict[str, int] | None = None
    documents_without_current_analysis_count: int | None = Field(default=None, ge=0)
    pending_confirmation_count: int | None = Field(default=None, ge=0)


class WorkbenchAssetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    active_count: int | None = Field(default=None, ge=0)
    generation_batch_status_counts: dict[str, int] | None = None
    latest_batch: WorkbenchLatestBatch | None = None


class WorkbenchAITasksSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    status_counts: dict[str, int] | None = None


class WorkbenchSummaryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: WorkbenchProjectSummary
    requirements: WorkbenchRequirementsSummary
    test_points: WorkbenchAssetSummary
    test_cases: WorkbenchAssetSummary
    ai_tasks: WorkbenchAITasksSummary
    generated_at: datetime


class WorkbenchSummaryMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str | None


class WorkbenchSummaryEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: WorkbenchSummaryData
    meta: WorkbenchSummaryMeta
