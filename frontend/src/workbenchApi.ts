import { apiRequest } from "./api";

export type WorkbenchProject = {
  id: string;
  organization_id: string;
  name: string;
  key: string;
  description: string | null;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
};

export type WorkbenchLatestBatch = {
  id: string;
  batch_no: number;
  status:
    "queued" | "running" | "succeeded" | "partial" | "failed" | "cancelled";
  created_at: string;
  finished_at: string | null;
};

export type WorkbenchRequirementsSummary = {
  available: boolean;
  document_count?: number | null;
  documents_without_version_count?: number | null;
  latest_version_parse_status_counts?: Record<string, number> | null;
  current_analysis_status_counts?: Record<string, number> | null;
  documents_without_current_analysis_count?: number | null;
  pending_confirmation_count?: number | null;
};

export type WorkbenchAssetSummary = {
  available: boolean;
  active_count?: number | null;
  generation_batch_status_counts?: Record<string, number> | null;
  latest_batch?: WorkbenchLatestBatch | null;
};

export type WorkbenchAITasksSummary = {
  available: boolean;
  status_counts?: Record<string, number> | null;
};

export type WorkbenchSummaryData = {
  project: WorkbenchProject;
  requirements: WorkbenchRequirementsSummary;
  test_points: WorkbenchAssetSummary;
  test_cases: WorkbenchAssetSummary;
  ai_tasks: WorkbenchAITasksSummary;
  generated_at: string;
};

export type WorkbenchSummaryEnvelope = {
  data: WorkbenchSummaryData;
  meta: { request_id: string | null };
};

export function getProjectWorkbenchSummary(projectId: string) {
  return apiRequest<WorkbenchSummaryEnvelope>(
    `/projects/${encodeURIComponent(projectId)}/workbench/summary`,
  );
}
