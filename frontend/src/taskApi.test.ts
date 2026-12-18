import { describe, expect, it, vi } from "vitest";
import { apiRequest } from "./api";
import {
  cancelProjectTask,
  listAllProjectTaskEvents,
  listProjectTaskAttempts,
  listProjectTasks,
  mergeTaskEvents,
  recoverProjectTaskEvents,
  type AITaskEvent,
} from "./taskApi";

vi.mock("./api", () => ({
  apiRequest: vi.fn(),
}));

describe("AI task API client", () => {
  it("sends the status filter to the server before pagination", async () => {
    /** 验证任务状态筛选通过服务端查询参数执行，而非仅过滤当前页。 */
    vi.mocked(apiRequest).mockResolvedValue({ data: [], meta: { total: 0 } });
    await listProjectTasks("project-1", 2, 20, "failed");
    expect(apiRequest).toHaveBeenCalledWith(
      "/projects/project-1/tasks?page=2&page_size=20&status=failed",
    );
  });

  it("loads the read-only attempt history for a task", async () => {
    /** 验证任务执行尝试使用独立只读接口读取。 */
    vi.mocked(apiRequest).mockResolvedValue({ data: [], meta: {} });
    await listProjectTaskAttempts("project-1", "task-1");
    expect(apiRequest).toHaveBeenCalledWith(
      "/projects/project-1/tasks/task-1/attempts",
    );
  });

  it("sends task cancellation to the project-scoped endpoint", async () => {
    /** 验证取消操作使用项目级 API，并通过 POST 请求提交。 */
    vi.mocked(apiRequest).mockResolvedValue({
      data: { id: "task-1", status: "cancelled" },
      meta: {},
    });
    await cancelProjectTask("project-1", "task-1");
    expect(apiRequest).toHaveBeenCalledWith(
      "/projects/project-1/tasks/task-1/cancel",
      { method: "POST" },
    );
  });

  it("recovers missing events using the persisted sequence cursor", async () => {
    /** 验证发现事件序号缺口时从最后连续序号后分页补读。 */
    const recovered = [
      {
        id: "event-11",
        task_id: "task-1",
        sequence_no: 11,
        event_type: "task.started",
        payload: {},
        created_at: "2026-12-18T00:00:00Z",
      },
      {
        id: "event-12",
        task_id: "task-1",
        sequence_no: 12,
        event_type: "task.failed",
        payload: {},
        created_at: "2026-12-18T00:00:01Z",
      },
    ] satisfies AITaskEvent[];
    vi.mocked(apiRequest).mockResolvedValue({ data: recovered, meta: {} });
    await expect(
      recoverProjectTaskEvents("project-1", "task-1", 10, 12),
    ).resolves.toEqual(recovered);
    expect(apiRequest).toHaveBeenCalledWith(
      "/projects/project-1/tasks/task-1/events?after_sequence=10&limit=100",
    );
  });

  it("merges events in sequence order without duplicating replayed events", () => {
    /** 验证 REST 补读与 SSE 重放合并后顺序稳定且序号唯一。 */
    const first = {
      id: "event-1",
      task_id: "task-1",
      sequence_no: 1,
      event_type: "task.queued",
      payload: {},
      created_at: "2026-12-18T00:00:00Z",
    } satisfies AITaskEvent;
    const second = {
      ...first,
      id: "event-2",
      sequence_no: 2,
      event_type: "task.started",
    };
    expect(mergeTaskEvents([second], [first, second])).toEqual([first, second]);
  });

  it("loads the complete event history across REST pages", async () => {
    /** 验证终态任务的事件历史超过单页上限时仍会连续读取后续页。 */
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      id: `event-${index + 1}`,
      task_id: "task-1",
      sequence_no: index + 1,
      event_type: "task.progress",
      payload: {},
      created_at: "2026-12-18T00:00:00Z",
    })) satisfies AITaskEvent[];
    const secondPage = [
      {
        id: "event-101",
        task_id: "task-1",
        sequence_no: 101,
        event_type: "task.succeeded",
        payload: {},
        created_at: "2026-12-18T00:01:00Z",
      },
    ] satisfies AITaskEvent[];
    vi.mocked(apiRequest)
      .mockResolvedValueOnce({
        data: firstPage,
        meta: { request_id: "page-1" },
      })
      .mockResolvedValueOnce({
        data: secondPage,
        meta: { request_id: "page-2" },
      });

    const result = await listAllProjectTaskEvents("project-1", "task-1");
    expect(result.data).toHaveLength(101);
    expect(result.data.at(-1)?.sequence_no).toBe(101);
    expect(apiRequest).toHaveBeenNthCalledWith(
      1,
      "/projects/project-1/tasks/task-1/events?after_sequence=0&limit=100",
    );
    expect(apiRequest).toHaveBeenNthCalledWith(
      2,
      "/projects/project-1/tasks/task-1/events?after_sequence=100&limit=100",
    );
  });
});
