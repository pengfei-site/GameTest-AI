import { apiRequest } from "./api";
import type { ApiEnvelope } from "./projectApi";

export type TestPointGenerationStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "partial"
  | "failed"
  | "cancelled";

export type TestPointReadiness = {
  analysis_id: string;
  can_generate_test_points: boolean;
  blockers: Array<{
    code: string;
    message: string;
    question_ids?: string[];
  }>;
  clarification_revision: number;
};

export type TestPointGenerationBatch = {
  id: string;
  organization_id: string;
  project_id: string;
  document_id: string;
  document_version_id: string;
  analysis_id: string;
  ai_task_id: string;
  batch_no: number;
  status: TestPointGenerationStatus;
  clarification_revision: number;
  context_schema_version: string;
  context_sha256: string;
  prompt_version_id: string;
  model_config_id: string;
  requested_by: string;
  started_at: string | null;
  finished_at: string | null;
  result_summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type TestPoint = {
  id: string;
  generation_batch_id: string;
  point_key: string;
  current_version_no: number;
  content: Record<string, unknown>;
  status: "active" | "deleted";
  created_at: string;
  updated_at: string;
};

export type TestPointVersion = {
  id: string;
  test_point_id: string;
  version_no: number;
  content: Record<string, unknown>;
  content_sha256: string;
  change_source: "generated" | "user_edit" | "system_update";
  change_summary: string | null;
  created_by: string | null;
  created_at: string;
};

export type TestPointGenerationAccepted = {
  task_id: string;
  resource_type: "test_point_generation_batch";
  resource_id: string;
  status: "queued";
  status_url: string;
  events_url: string;
};

export type ProjectTask = {
  id: string;
  project_id: string;
  task_type: string;
  status: TestPointGenerationStatus;
  business_type: string;
  business_id: string;
  progress: { current: number; total: number };
  error: { code: string | null; message: string | null } | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export function getTestPointReadiness(projectId: string, analysisId: string) {
  return apiRequest<ApiEnvelope<TestPointReadiness>>(
    `/projects/${projectId}/analyses/${analysisId}/generation-readiness`,
  );
}

export function createTestPointGenerationBatch(
  projectId: string,
  analysisId: string,
  input: {
    generation_profile: string;
    expected_clarification_revision: number;
    options: {
      include_boundary_cases: boolean;
      include_negative_cases: boolean;
    };
  },
  idempotencyKey: string,
) {
  return apiRequest<ApiEnvelope<TestPointGenerationAccepted>>(
    `/projects/${projectId}/analyses/${analysisId}/test-point-generation-batches`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    },
  );
}

export function listTestPointGenerationBatches(projectId: string) {
  return apiRequest<ApiEnvelope<TestPointGenerationBatch[]>>(
    `/projects/${projectId}/test-point-generation-batches`,
  );
}

export function getTestPointGenerationBatch(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestPointGenerationBatch>>(
    `/projects/${projectId}/test-point-generation-batches/${batchId}`,
  );
}

export function listTestPoints(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestPoint[]>>(
    `/projects/${projectId}/test-point-generation-batches/${batchId}/test-points`,
  );
}

export function getTestPoint(projectId: string, testPointId: string) {
  return apiRequest<ApiEnvelope<TestPoint>>(
    `/projects/${projectId}/test-points/${testPointId}`,
  );
}

export function listTestPointVersions(projectId: string, testPointId: string) {
  return apiRequest<ApiEnvelope<TestPointVersion[]>>(
    `/projects/${projectId}/test-points/${testPointId}/versions`,
  );
}

export function updateTestPoint(
  projectId: string,
  testPointId: string,
  input: {
    expected_version_no: number;
    content: Record<string, unknown>;
    change_summary: string | null;
  },
) {
  return apiRequest<ApiEnvelope<TestPoint>>(
    `/projects/${projectId}/test-points/${testPointId}`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export function getProjectTask(projectId: string, taskId: string) {
  return apiRequest<ApiEnvelope<ProjectTask>>(
    `/projects/${projectId}/tasks/${taskId}`,
  );
}
