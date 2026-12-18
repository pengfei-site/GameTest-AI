import { apiRequest } from "./api";
import type { ApiEnvelope } from "./projectApi";

export type AITaskStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "partial"
  | "failed"
  | "cancel_requested"
  | "cancelled";

export type AITask = {
  id: string;
  organization_id: string;
  project_id: string;
  task_type: string;
  status: AITaskStatus;
  business_type: string | null;
  business_id: string | null;
  model_config_id: string | null;
  prompt_version_id: string | null;
  progress: { current: number; total: number };
  result_resource: { type?: string; id?: string } | null;
  error: { code: string | null; message: string | null } | null;
  error_code: string | null;
  error_message: string | null;
  created_by: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type AITaskEvent = {
  id: string;
  task_id: string;
  sequence_no: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
};

export function listProjectTasks(projectId: string, page = 1, pageSize = 20) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<AITask[]>>(
    `/projects/${projectId}/tasks?${query}`,
  );
}

export function getProjectTask(projectId: string, taskId: string) {
  return apiRequest<ApiEnvelope<AITask>>(
    `/projects/${projectId}/tasks/${taskId}`,
  );
}

export function listProjectTaskEvents(
  projectId: string,
  taskId: string,
  afterSequence = 0,
  limit = 50,
) {
  const query = new URLSearchParams({
    after_sequence: String(afterSequence),
    limit: String(limit),
  });
  return apiRequest<ApiEnvelope<AITaskEvent[]>>(
    `/projects/${projectId}/tasks/${taskId}/events?${query}`,
  );
}
