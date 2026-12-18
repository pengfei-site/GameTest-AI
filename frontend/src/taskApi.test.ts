import { describe, expect, it, vi } from "vitest";
import { apiRequest } from "./api";
import {
  listProjectTaskAttempts,
  listProjectTasks,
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
});
