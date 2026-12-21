import { apiFileRequest, apiRequest } from "./api";
import type { ApiEnvelope } from "./projectApi";
import type { TestPointBatch } from "./testPointApi";

export type TestCaseStep = {
  step_no: number;
  action: string;
  expected_result: string;
};

export type TestCaseContent = {
  title: string;
  objective: string;
  preconditions: string[];
  steps: TestCaseStep[];
  postconditions: string[];
  priority: "P0" | "P1" | "P2" | "P3";
  test_data: Record<string, unknown>;
};

export type TestCaseGenerationBatch = {
  id: string;
  project_id: string;
  source_test_point_batch_id: string;
  ai_task_id: string;
  batch_no: number;
  status:
    "queued" | "running" | "succeeded" | "partial" | "failed" | "cancelled";
  can_export?: boolean;
  prompt_version_id: string;
  model_config_id: string;
  requested_by: string;
  started_at: string | null;
  finished_at: string | null;
  result_summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type TestCaseModuleOwnership = {
  analysis_id: string;
  module_id: string;
  module_key: string;
  module_name: string;
  is_other: boolean;
};

export type TestCaseGenerationItem = {
  id: string;
  test_case_generation_batch_id: string;
  test_point_snapshot_id: string;
  source_snapshot: {
    id: string;
    analysis_id: string;
    module_id: string;
    module_key: string;
    module_name: string;
    is_other: boolean;
    source_test_point_batch_id: string;
    source_test_point_id: string;
    source_test_point_version_id: string;
    point_key: string;
    content_snapshot: Record<string, unknown>;
    content_sha256: string;
    created_at: string;
  } | null;
  status: string;
  generated_count: number;
  validation_summary: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
};

export type TestCase = TestCaseModuleOwnership & {
  id: string;
  project_id: string;
  test_case_generation_batch_id: string;
  generation_item_id: string;
  test_point_snapshot_id: string;
  case_key: string;
  current_version_id: string;
  current_version_no: number;
  current_content: TestCaseContent;
  status: "active" | "deleted";
  created_at: string;
  updated_at: string;
};

export type TestCaseVersion = TestCaseModuleOwnership & {
  id: string;
  test_case_id: string;
  version_no: number;
  content: TestCaseContent;
  content_sha256: string;
  change_source: "generated" | "user_edit" | "system_update";
  change_summary: string | null;
  created_by: string | null;
  created_at: string;
};

export type TestCaseGenerationAccepted = {
  task_id: string;
  resource_type: "test_case_generation_batch";
  resource_id: string;
  status: "queued";
  status_url: string;
  events_url: string;
};

export function listTestCaseBatches(
  projectId: string,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<TestCaseGenerationBatch[]>>(
    `/projects/${projectId}/test-case-generation-batches?${query}`,
  );
}

export function getTestCaseBatch(projectId: string, batchId: string) {
  return apiRequest<ApiEnvelope<TestCaseGenerationBatch>>(
    `/projects/${projectId}/test-case-generation-batches/${batchId}`,
  );
}

export function listTestCaseItems(
  projectId: string,
  batchId: string,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<TestCaseGenerationItem[]>>(
    `/projects/${projectId}/test-case-generation-batches/${batchId}/items?${query}`,
  );
}

export function getTestCaseItem(
  projectId: string,
  batchId: string,
  itemId: string,
) {
  return apiRequest<ApiEnvelope<TestCaseGenerationItem>>(
    `/projects/${projectId}/test-case-generation-batches/${batchId}/items/${itemId}`,
  );
}

export function listGeneratedTestCases(
  projectId: string,
  batchId: string,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<TestCase[]>>(
    `/projects/${projectId}/test-case-generation-batches/${batchId}/test-cases?${query}`,
  );
}

export function getTestCase(projectId: string, caseId: string) {
  return apiRequest<ApiEnvelope<TestCase>>(
    `/projects/${projectId}/test-cases/${caseId}`,
  );
}

export function listTestCaseVersions(
  projectId: string,
  caseId: string,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<TestCaseVersion[]>>(
    `/projects/${projectId}/test-cases/${caseId}/versions?${query}`,
  );
}

export function createTestCaseGenerationBatch(
  projectId: string,
  sourceBatchId: string,
  input: {
    generation_profile: string;
    options: { include_test_data: boolean; include_preconditions: boolean };
    selection: { mode: "all_eligible" };
  },
  idempotencyKey: string,
) {
  return apiRequest<ApiEnvelope<TestCaseGenerationAccepted>>(
    `/projects/${projectId}/test-point-generation-batches/${sourceBatchId}/test-case-generation-batches`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    },
  );
}

export function updateTestCase(
  projectId: string,
  caseId: string,
  input: {
    expected_version_no: number;
    content: TestCaseContent;
    change_summary: string | null;
  },
) {
  return apiRequest<ApiEnvelope<TestCase>>(
    `/projects/${projectId}/test-cases/${caseId}`,
    { method: "PATCH", body: JSON.stringify(input) },
  );
}

export type SourceTestPointBatch = TestPointBatch;


function exportFilename(response: Response, batchId: string): string {
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      // Fall through to the quoted filename or deterministic default.
    }
  }
  const quoted = disposition.match(/filename="?([^";]+)"?/i)?.[1];
  return quoted ?? "test-cases-" + batchId + ".xlsx";
}

export async function exportTestCaseBatch(projectId: string, batchId: string): Promise<void> {
  const response = await apiFileRequest(
    "/projects/" + projectId + "/test-case-generation-batches/" + batchId + "/test-cases/export",
  );
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = exportFilename(response, batchId);
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}
