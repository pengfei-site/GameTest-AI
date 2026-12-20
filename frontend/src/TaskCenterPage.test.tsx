import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { setAccessToken } from "./authToken";
import { listProjects } from "./projectApi";
import { listMyOrganizations } from "./identity";
import {
  createRequirementAnalysisTask,
  createTestPointGenerationBatch,
  getRequirementAnalysis,
} from "./requirementApi";
import { getTestPointBatch } from "./testPointApi";
import {
  cancelProjectTask,
  getProjectTask,
  listProjectTaskAttempts,
  listProjectTaskEvents,
  listProjectTasks,
  type AITask,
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

vi.mock("./requirementApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./requirementApi")>()),
  createRequirementAnalysisTask: vi.fn(),
  createTestPointGenerationBatch: vi.fn(),
  getRequirementAnalysis: vi.fn(),
}));

vi.mock("./testPointApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./testPointApi")>()),
  getTestPointBatch: vi.fn(),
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
  vi.clearAllMocks();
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

  it("uses the projectId query parameter as the initial project context", async () => {
    /** 验证从项目工作台进入任务中心时，优先定位指定项目而非项目列表首项。 */
    const organization = {
      id: "org-task-deep-link",
      name: "任务深链组织",
      slug: "task-deep-link",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const firstProject = {
      id: "project-first",
      organization_id: organization.id,
      name: "首个项目",
      key: "FIRST",
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    };
    const requestedProject = {
      ...firstProject,
      id: "project-deep-link",
      name: "深链目标项目",
      key: "TARGET",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [organization],
      meta: { request_id: "organizations" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [firstProject, requestedProject],
      meta: { request_id: "projects" },
    });
    vi.mocked(listProjectTasks).mockResolvedValue({
      data: [],
      meta: { request_id: "tasks", page: 1, page_size: 20, total: 0 },
    });
    window.history.pushState({}, "", "/tasks?projectId=project-deep-link");
    render(<App />);
    const projectSelect = await screen.findByRole("combobox", {
      name: "任务所属项目",
    });
    expect(projectSelect).toHaveValue("project-deep-link");
    expect(listProjectTasks).toHaveBeenCalledWith(
      "project-deep-link",
      1,
      20,
      undefined,
    );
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
      relaunch: null,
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
    expect(
      screen.queryByRole("button", { name: "重新发起任务" }),
    ).not.toBeInTheDocument();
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

  it("relaunches a failed requirement analysis through the business creation API", async () => {
    /** 验证失败的需求分析通过原文档版本和原配置创建新分析任务，不修改旧任务。 */
    const organization = {
      id: "org-relaunch-requirement",
      name: "Relaunch Org",
      slug: "relaunch-org",
      status: "active" as const,
      created_at: "2026-12-18T00:00:00Z",
    };
    const project = {
      id: "project-relaunch-requirement",
      organization_id: organization.id,
      name: "Relaunch Project",
      key: "RLP",
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      updated_at: "2026-12-18T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    };
    const task: AITask = {
      id: "task-failed-requirement",
      organization_id: organization.id,
      project_id: project.id,
      task_type: "requirement_analysis",
      status: "failed",
      business_type: "requirement_analysis",
      business_id: "analysis-failed",
      model_config_id: "model-1",
      prompt_version_id: "prompt-1",
      progress: { current: 0, total: 0 },
      relaunch: { type: "requirement_analysis" },
      result_resource: {
        type: "requirement_analysis",
        id: "analysis-failed",
        href: "/requirements?projectId=project-relaunch-requirement&documentId=document-1&versionId=version-1&analysisId=analysis-failed",
      },
      error: { code: "PROVIDER_ERROR", message: "Provider unavailable" },
      error_code: "PROVIDER_ERROR",
      error_message: "Provider unavailable",
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      started_at: "2026-12-18T00:00:01Z",
      finished_at: "2026-12-18T00:00:02Z",
    };
    const analysis = {
      id: "analysis-failed",
      requirement_document_id: "document-1",
      document_version_id: "version-1",
      revision_no: 2,
      is_current: true,
      status: "failed" as const,
      analysis_schema_version: "1.0",
      analysis_result: null,
      analysis_sha256: null,
      source_content_sha256: "a".repeat(64),
      clarification_revision: 0,
      created_at: "2026-12-18T00:00:00Z",
      finished_at: "2026-12-18T00:00:02Z",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [organization],
      meta: { request_id: "org" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [project],
      meta: { request_id: "project" },
    });
    vi.mocked(listProjectTasks).mockResolvedValue({
      data: [task],
      meta: { request_id: "tasks", total: 1 },
    });
    vi.mocked(getProjectTask).mockResolvedValue({
      data: task,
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
    vi.mocked(getRequirementAnalysis).mockResolvedValue({
      data: analysis,
      meta: { request_id: "analysis" },
    });
    vi.mocked(createRequirementAnalysisTask)
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce({
        data: {
          analysis: { ...analysis, id: "analysis-new", status: "queued" },
          task: {
            id: "task-new-requirement",
            task_type: "requirement_analysis",
            status: "queued",
            business_type: "requirement_analysis",
            business_id: "analysis-new",
            created_at: "2026-12-18T00:01:00Z",
          },
        },
        meta: { request_id: "create-analysis" },
      });

    window.history.pushState({}, "", "/tasks");
    render(<App />);
    const relaunchButton = await screen.findByRole("button", {
      name: "重新发起任务",
    });
    fireEvent.click(relaunchButton);
    expect(await screen.findByText(/网络连接中断/)).toBeInTheDocument();

    fireEvent.click(relaunchButton);
    expect(
      await screen.findByText(/已创建新任务 task-new-requirement/),
    ).toBeInTheDocument();
    const relaunchCalls = vi.mocked(createRequirementAnalysisTask).mock.calls;
    expect(relaunchCalls).toHaveLength(2);
    expect(relaunchCalls[0]?.[4]).toBe(relaunchCalls[1]?.[4]);
    expect(createRequirementAnalysisTask).toHaveBeenCalledWith(
      project.id,
      "document-1",
      "version-1",
      {
        model_config_id: "model-1",
        prompt_version_id: "prompt-1",
        analysis_schema_version: "1.0",
      },
      expect.any(String),
    );
  });

  it("relaunches test point generation using the latest clarification revision and frozen options", async () => {
    /** 验证测试点重新发起读取当前确认修订，并复用原生成配置创建全新批次任务。 */
    const organization = {
      id: "org-relaunch-test-points",
      name: "Relaunch Org",
      slug: "relaunch-test-points",
      status: "active" as const,
      created_at: "2026-12-18T00:00:00Z",
    };
    const project = {
      id: "project-relaunch-test-points",
      organization_id: organization.id,
      name: "Relaunch Project",
      key: "RTP",
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      updated_at: "2026-12-18T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    };
    const task: AITask = {
      id: "task-failed-test-points",
      organization_id: organization.id,
      project_id: project.id,
      task_type: "test_point_generation",
      status: "failed",
      business_type: "test_point_generation",
      business_id: "batch-failed",
      model_config_id: "model-1",
      prompt_version_id: "prompt-2",
      progress: { current: 0, total: 0 },
      relaunch: {
        type: "test_point_generation",
        generation_profile: "default",
        options: {
          include_boundary_cases: true,
          include_negative_cases: false,
        },
      },
      result_resource: {
        type: "test_point_generation_batch",
        id: "batch-failed",
        href: "/test-points?projectId=project-relaunch-test-points&batchId=batch-failed",
      },
      error: { code: "PROVIDER_ERROR", message: "Provider unavailable" },
      error_code: "PROVIDER_ERROR",
      error_message: "Provider unavailable",
      created_by: "user-1",
      created_at: "2026-12-18T00:00:00Z",
      started_at: "2026-12-18T00:00:01Z",
      finished_at: "2026-12-18T00:00:02Z",
    };
    const analysis = {
      id: "analysis-source",
      requirement_document_id: "document-1",
      document_version_id: "version-1",
      revision_no: 1,
      is_current: true,
      status: "succeeded" as const,
      analysis_schema_version: "1.0",
      analysis_result: {},
      analysis_sha256: "b".repeat(64),
      source_content_sha256: "a".repeat(64),
      clarification_revision: 7,
      created_at: "2026-12-18T00:00:00Z",
      finished_at: "2026-12-18T00:00:02Z",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [organization],
      meta: { request_id: "org" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [project],
      meta: { request_id: "project" },
    });
    vi.mocked(listProjectTasks).mockResolvedValue({
      data: [task],
      meta: { request_id: "tasks", total: 1 },
    });
    vi.mocked(getProjectTask).mockResolvedValue({
      data: task,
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
    vi.mocked(getTestPointBatch).mockResolvedValue({
      data: {
        id: "batch-failed",
        project_id: project.id,
        analysis_id: "analysis-source",
        document_id: "document-1",
        document_version_id: "version-1",
        ai_task_id: task.id,
        batch_no: 3,
        status: "failed",
        clarification_revision: 6,
        context_schema_version: "1.0",
        context_sha256: "c".repeat(64),
        result_summary: {},
        created_at: "2026-12-18T00:00:00Z",
        finished_at: "2026-12-18T00:00:02Z",
      },
      meta: { request_id: "batch" },
    });
    vi.mocked(getRequirementAnalysis).mockResolvedValue({
      data: analysis,
      meta: { request_id: "analysis" },
    });
    vi.mocked(createTestPointGenerationBatch).mockResolvedValue({
      data: {
        task_id: "task-new-test-points",
        resource_type: "test_point_generation_batch",
        resource_id: "batch-new",
        status: "queued",
        status_url: "/api/v1/ai-tasks/task-new-test-points",
        events_url: "/api/v1/ai-tasks/task-new-test-points/events",
      },
      meta: { request_id: "create-batch" },
    });

    window.history.pushState({}, "", "/tasks");
    render(<App />);
    fireEvent.click(
      await screen.findByRole("button", { name: "重新发起任务" }),
    );

    expect(
      await screen.findByText(/已创建新任务 task-new-test-points/),
    ).toBeInTheDocument();
    expect(createTestPointGenerationBatch).toHaveBeenCalledWith(
      project.id,
      "analysis-source",
      {
        expected_clarification_revision: 7,
        generation_profile: "default",
        options: {
          include_boundary_cases: true,
          include_negative_cases: false,
        },
      },
      expect.any(String),
    );
  });

  it.each([
    [401, "登录状态已失效，请重新登录。"],
    [403, "当前账号无权访问该项目或任务，或资源已不存在。"],
  ] as const)(
    "blocks relaunch and explains task detail HTTP %s errors",
    async (status, message) => {
      /** 验证认证过期和权限拒绝时不允许基于列表缓存执行重新发起。 */
      const organization = {
        id: "org-task-auth-boundary",
        name: "Task Auth Boundary",
        slug: "task-auth-boundary",
        status: "active" as const,
        created_at: "2026-12-18T00:00:00Z",
      };
      const project = {
        id: "project-task-auth-boundary",
        organization_id: organization.id,
        name: "Task Auth Project",
        key: "TAP",
        description: null,
        status: "active" as const,
        created_by: "user-1",
        created_at: "2026-12-18T00:00:00Z",
        updated_at: "2026-12-18T00:00:00Z",
        deleted_at: null,
        deleted_previous_status: null,
      };
      const task: AITask = {
        id: "task-auth-boundary",
        organization_id: organization.id,
        project_id: project.id,
        task_type: "requirement_analysis",
        status: "failed",
        business_type: "requirement_analysis",
        business_id: "analysis-auth-boundary",
        model_config_id: "model-1",
        prompt_version_id: "prompt-1",
        progress: { current: 0, total: 0 },
        relaunch: { type: "requirement_analysis" },
        result_resource: {
          type: "requirement_analysis",
          id: "analysis-auth-boundary",
          href: "/requirements?projectId=project-task-auth-boundary&documentId=document-1&versionId=version-1&analysisId=analysis-auth-boundary",
        },
        error: null,
        error_code: null,
        error_message: null,
        created_by: "user-1",
        created_at: "2026-12-18T00:00:00Z",
        started_at: "2026-12-18T00:00:01Z",
        finished_at: "2026-12-18T00:00:02Z",
      };
      vi.mocked(listMyOrganizations).mockResolvedValue({
        data: [organization],
        meta: { request_id: "org" },
      });
      vi.mocked(listProjects).mockResolvedValue({
        data: [project],
        meta: { request_id: "project" },
      });
      vi.mocked(listProjectTasks).mockResolvedValue({
        data: [task],
        meta: { request_id: "tasks", total: 1 },
      });
      vi.mocked(getProjectTask).mockRejectedValue(
        new ApiError("Request rejected", status),
      );
      vi.mocked(listProjectTaskAttempts).mockResolvedValue({
        data: [],
        meta: { request_id: "attempts" },
      });
      vi.mocked(listProjectTaskEvents).mockResolvedValue({
        data: [],
        meta: { request_id: "events" },
      });

      window.history.pushState({}, "", "/tasks");
      render(<App />);

      expect(await screen.findByRole("alert")).toHaveTextContent(message);
      expect(
        screen.queryByRole("button", { name: "重新发起任务" }),
      ).not.toBeInTheDocument();
      expect(createRequirementAnalysisTask).not.toHaveBeenCalled();
    },
  );
});
