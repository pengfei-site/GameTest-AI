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

export type AITaskRelaunch =
  | { type: "requirement_analysis" }
  | {
      type: "test_point_generation";
      generation_profile: string;
      options: Record<string, unknown>;
    };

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
  relaunch?: AITaskRelaunch | null;
  result_resource: {
    type:
      | "requirement_analysis"
      | "test_point_generation_batch"
      | "test_case_generation_batch";
    id: string;
    href: string;
  } | null;
  error: { code: string | null; message: string | null } | null;
  error_code: string | null;
  error_message: string | null;
  created_by: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type AITaskAttempt = {
  id: string;
  task_id: string;
  attempt_no: number;
  status: "running" | "succeeded" | "failed" | "cancelled";
  started_at: string;
  finished_at: string | null;
  error_code: string | null;
  error_message: string | null;
};

export type AITaskEvent = {
  id: string;
  task_id: string;
  sequence_no: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
};

export function listProjectTasks(
  projectId: string,
  page = 1,
  pageSize = 20,
  status?: AITaskStatus,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (status) query.set("status", status);
  return apiRequest<ApiEnvelope<AITask[]>>(
    `/projects/${projectId}/tasks?${query}`,
  );
}

export function getProjectTask(projectId: string, taskId: string) {
  return apiRequest<ApiEnvelope<AITask>>(
    `/projects/${projectId}/tasks/${taskId}`,
  );
}

export function listProjectTaskAttempts(projectId: string, taskId: string) {
  return apiRequest<ApiEnvelope<AITaskAttempt[]>>(
    `/projects/${projectId}/tasks/${taskId}/attempts`,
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

/** 请求取消任务；最终状态以服务端响应为准。 */
export function cancelProjectTask(projectId: string, taskId: string) {
  return apiRequest<ApiEnvelope<AITask>>(
    `/projects/${projectId}/tasks/${taskId}/cancel`,
    { method: "POST" },
  );
}

/** 完整读取任务事件历史；每页最多 100 条，避免终态任务只显示首屏事件。 */
export async function listAllProjectTaskEvents(
  projectId: string,
  taskId: string,
): Promise<ApiEnvelope<AITaskEvent[]>> {
  const allEvents: AITaskEvent[] = [];
  let cursor = 0;
  let meta: ApiEnvelope<AITaskEvent[]>["meta"] = { request_id: "" };
  while (true) {
    const response = await listProjectTaskEvents(
      projectId,
      taskId,
      cursor,
      100,
    );
    allEvents.push(...response.data);
    meta = response.meta;
    const nextCursor = response.data.reduce(
      (maximum, event) => Math.max(maximum, event.sequence_no),
      cursor,
    );
    if (response.data.length < 100 || nextCursor <= cursor) break;
    cursor = nextCursor;
  }
  return { data: mergeTaskEvents([], allEvents), meta };
}

/** 按持久化序号合并任务事件，保证顺序稳定且重复事件只保留一份。 */
export function mergeTaskEvents(
  current: AITaskEvent[],
  incoming: AITaskEvent[],
): AITaskEvent[] {
  const bySequence = new Map<number, AITaskEvent>();
  for (const event of current) bySequence.set(event.sequence_no, event);
  for (const event of incoming) {
    if (!bySequence.has(event.sequence_no)) {
      bySequence.set(event.sequence_no, event);
    }
  }
  return [...bySequence.values()].sort(
    (left, right) => left.sequence_no - right.sequence_no,
  );
}

/** 在检测到 SSE 序号缺口时，按服务端分页契约补读缺失事件。 */
export async function recoverProjectTaskEvents(
  projectId: string,
  taskId: string,
  afterSequence: number,
  beforeSequence: number,
): Promise<AITaskEvent[]> {
  const recovered: AITaskEvent[] = [];
  let cursor = afterSequence;
  while (cursor < beforeSequence - 1) {
    const response = await listProjectTaskEvents(
      projectId,
      taskId,
      cursor,
      100,
    );
    if (response.data.length === 0) break;
    recovered.push(...response.data);
    const nextCursor = response.data.reduce(
      (maximum, event) => Math.max(maximum, event.sequence_no),
      cursor,
    );
    if (nextCursor <= cursor) break;
    cursor = nextCursor;
    if (response.data.length < 100) break;
  }
  return recovered;
}
