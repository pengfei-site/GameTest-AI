import { apiRequest } from "./api";
import type { ApiEnvelope } from "./projectApi";

export type TestPointBatch = {
  id: string;
  project_id: string;
  analysis_id: string;
  document_id: string;
  document_version_id: string;
  ai_task_id: string;
  batch_no: number;
  status:
    "queued" | "running" | "succeeded" | "partial" | "failed" | "cancelled";
  clarification_revision: number;
  context_schema_version: string;
  context_sha256: string;
  result_summary: Record<string, unknown>;
  created_at: string;
  finished_at: string | null;
};

export type TestPointContent = {
  module: string;
  point_id: string;
  requirement_id: string;
  category:
    "positive" | "negative" | "boundary" | "exception" | "state" | "data";
  title: string;
  test_objective: string;
  coverage_description: string;
  priority: "P0" | "P1" | "P2" | "P3";
  source_rule: string;
};

export type TestPoint = {
  id: string;
  analysis_id: string;
  module_id: string;
  module_key: string;
  module_name: string;
  is_other: boolean;
  generation_batch_id: string;
  point_key: string;
  current_version_no: number;
  content: TestPointContent;
  status: "active" | "deleted";
  created_at: string;
  updated_at: string;
};

export type TestPointVersion = {
  id: string;
  test_point_id: string;
  analysis_id: string;
  module_id: string;
  module_key: string;
  module_name: string;
  is_other: boolean;
  version_no: number;
  content: TestPointContent;
  content_sha256: string;
  change_source: "generated" | "user_edit" | "system_update";
  change_summary: string | null;
  created_by: string | null;
  created_at: string;
};

export type TestPointSourceContext = {
  batch_id: string;
  analysis_id: string;
  document_id: string;
  document_version_id: string;
  clarification_revision: number;
  context_schema_version: string;
  context_sha256: string;
  document_version_sha256: string | null;
  modules: Array<{
    module_id: string;
    module_key: string;
    module_name: string;
    is_other: boolean;
  }>;
  business_rules: Array<{
    rule_id: string;
    module_id?: string;
    module_key?: string;
    module_name?: string;
    rule_text: string;
    status?: string;
  }>;
  resolved_questions: Array<{
    question_id: string;
    question_key: string | null;
    question_text: string;
    resolution_event_id: string;
    resolution_revision: number;
    resolution_text: string;
  }>;
};

export function listTestPointBatches(projectId: string) {
  return apiRequest<ApiEnvelope<TestPointBatch[]>>(
    `/projects/${projectId}/test-point-generation-batches`,
  );
}

export function getTestPointBatch(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestPointBatch>>(
    `/projects/${projectId}/test-point-generation-batches/${batchId}`,
  );
}

export function listBatchTestPoints(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestPoint[]>>(
    `/projects/${projectId}/test-point-generation-batches/${batchId}/test-points`,
  );
}

export function getTestPointSourceContext(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestPointSourceContext>>(
    `/projects/${projectId}/test-point-generation-batches/${batchId}/source-context`,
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
    content: TestPointContent;
    change_summary: string | null;
  },
) {
  return apiRequest<ApiEnvelope<TestPoint>>(
    `/projects/${projectId}/test-points/${testPointId}`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}
