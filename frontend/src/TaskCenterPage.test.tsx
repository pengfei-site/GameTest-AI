import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { useAuthStore } from "./authStore";
import { setAccessToken } from "./authToken";
import { listProjects } from "./projectApi";
import { listMyOrganizations } from "./identity";
import {
  cancelProjectTask,
  getProjectTask,
  listProjectTaskAttempts,
  listProjectTaskEvents,
  listProjectTasks,
} from "./taskApi";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  restoreSession: vi.fn(async () => {
    setAccessToken("test-access-token");
    return true;
  }),
}));

vi.mock("./projectApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./projectApi")>()),
  listProjects: vi.fn(),
}));

vi.mock("./taskApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./taskApi")>()),
  cancelProjectTask: vi.fn(),
  getProjectTask: vi.fn(),
  listProjectTaskAttempts: vi.fn(),
  listProjectTaskEvents: vi.fn(),
  listProjectTasks: vi.fn(),
}));

vi.mock("./taskEventStream", () => ({
  subscribeTaskEventStream: vi.fn(() => ({
    close: vi.fn(),
    done: Promise.resolve(),
  })),
}));

vi.mock("./identity", () => ({
  getCurrentUser: vi.fn().mockResolvedValue({
    data: {
      id: "user-1",
      email: "tester@example.com",
      display_name: "Tester",
    },
  }),
  listMyOrganizations: vi.fn().mockResolvedValue({ data: [] }),
  logout: vi.fn(),
}));

beforeEach(() => {
  setAccessToken("test-access-token");
  useAuthStore.getState().setAccessToken("test-access-token");
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [],
    );
});

afterEach(() => {
  cleanup();
  useAuthStore.getState().clear();
  setAccessToken(null);
  document.documentElement.removeAttribute("data-theme");
});

describe("AI task center route", () => {
  it("renders the task center and active navigation entry", async () => {
    /** 验证 AI 任务中心路由已接入应用壳并显示真实工作区标题。 */
    window.history.pushState({}, "", "/tasks");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "AI 任务中心" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /AI 任务中心/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText("尚未选择组织")).toBeInTheDocument();
  });

  it("cancels a queued task and renders the server-confirmed terminal state", async () => {
    /** 验证排队任务取消后，以服务端返回的 cancelled 状态更新详情和操作反馈。 */
    const organization = {
      id: "org-task-cancel",
      name: "Task Cancel Org",
      slug: "task-cancel-org",
      status: "active" as const,
      created_at: "2026-12-18T00:00:00Z",
    };
    const project = {
      id: "project-task-cancel",
      organization_id: organization.id,
      name: "Task Cancel Project",
      key: "TCP",
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      updated_at: "2026-12-18T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    };
    const queuedTask = {
      id: "task-cancel",
      organization_id: organization.id,
      project_id: project.id,
      task_type: "requirement_analysis",
      status: "queued" as const,
      business_type: "requirement_analysis",
      business_id: "analysis-1",
      model_config_id: null,
      prompt_version_id: null,
      progress: { current: 0, total: 0 },
      result_resource: {
        type: "requirement_analysis" as const,
        id: "analysis-1",
        href: "/requirements?projectId=project-task-cancel&documentId=document-1&versionId=version-1&analysisId=analysis-1",
      },
      error: null,
      error_code: null,
      error_message: null,
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      started_at: null,
      finished_at: null,
    };
    const cancelledTask = {
      ...queuedTask,
      status: "cancelled" as const,
      finished_at: "2026-12-18T00:01:00Z",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [organization],
      meta: { request_id: "org-request" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [project],
      meta: { request_id: "project-request" },
    });
    vi.mocked(listProjectTasks)
      .mockResolvedValueOnce({
        data: [queuedTask],
        meta: { request_id: "task-list", total: 1 },
      })
      .mockResolvedValue({
        data: [cancelledTask],
        meta: { request_id: "task-list-refresh", total: 1 },
      });
    vi.mocked(getProjectTask).mockResolvedValue({
      data: queuedTask,
      meta: { request_id: "task-detail" },
    });
    vi.mocked(listProjectTaskAttempts).mockResolvedValue({
      data: [],
      meta: { request_id: "attempts" },
    });
    vi.mocked(listProjectTaskEvents).mockResolvedValue({
      data: [],
      meta: { request_id: "events" },
    });
    vi.mocked(cancelProjectTask).mockResolvedValue({
      data: cancelledTask,
      meta: { request_id: "cancel" },
    });

    window.history.pushState({}, "", "/tasks");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "取消任务" }));

    expect(await screen.findByText("任务已取消。")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /打开需求分析记录/ }),
    ).toHaveAttribute(
      "href",
      "/requirements?projectId=project-task-cancel&documentId=document-1&versionId=version-1&analysisId=analysis-1",
    );
    expect(cancelProjectTask).toHaveBeenCalledWith(project.id, queuedTask.id);
    expect(
      within(screen.getByRole("region", { name: "任务列表" })).getByText(
        "已取消",
      ),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: "任务详情" })).getByText(
        "已取消",
      ),
    ).toBeInTheDocument();
  });
});
