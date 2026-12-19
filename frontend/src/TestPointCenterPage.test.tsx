import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { TestPointCenterPage } from "./TestPointCenterPage";
import {
  getTestPointSourceContext,
  listBatchTestPoints,
  listTestPointBatches,
  listTestPointVersions,
  updateTestPoint,
} from "./testPointApi";
import { listProjects } from "./projectApi";

vi.mock("./projectApi", () => ({ listProjects: vi.fn() }));
vi.mock("./testPointApi", () => ({
  getTestPointSourceContext: vi.fn(),
  listBatchTestPoints: vi.fn(),
  listTestPointBatches: vi.fn(),
  listTestPointVersions: vi.fn(),
  updateTestPoint: vi.fn(),
}));

const organizationId = "org-00000000-0000-4000-8000-000000000001";
const projectId = "project-00000000-0000-4000-8000-000000000001";
const batchId = "batch-00000000-0000-4000-8000-000000000001";
const pointId1 = "point-00000000-0000-4000-8000-000000000001";
const pointId2 = "point-00000000-0000-4000-8000-000000000002";

const project = {
  id: projectId,
  organization_id: organizationId,
  name: "登录系统",
  key: "LOGIN",
  description: null,
  status: "active" as const,
  created_by: "user-1",
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  deleted_at: null,
  deleted_previous_status: null,
};

const batch = {
  id: batchId,
  project_id: projectId,
  analysis_id: "analysis-1",
  document_id: "document-1",
  document_version_id: "document-version-1",
  ai_task_id: "task-1",
  batch_no: 3,
  status: "succeeded" as const,
  clarification_revision: 2,
  context_schema_version: "1",
  context_sha256: "a".repeat(64),
  result_summary: {},
  created_at: "2026-12-01T00:00:00Z",
  finished_at: "2026-12-01T00:01:00Z",
};

function testPoint(
  id: string,
  pointKey: string,
  title: string,
  category: "positive" | "negative",
  priority: "P0" | "P1",
) {
  return {
    id,
    analysis_id: "analysis-1",
    module_id: "module-login",
    module_key: "LOGIN",
    module_name: "账号登录模块",
    is_other: false,
    generation_batch_id: batchId,
    point_key: pointKey,
    current_version_no: 1,
    content: {
      module: "账号登录",
      point_id: pointKey,
      requirement_id: "RULE-LOGIN-01",
      category,
      title,
      test_objective: title,
      coverage_description: "覆盖登录输入和结果反馈。",
      priority,
      source_rule: "用户可以使用邮箱登录。",
    },
    status: "active" as const,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  };
}

const firstPoint = testPoint(
  pointId1,
  "TP-0001",
  "邮箱登录成功",
  "positive",
  "P1",
);
const secondPoint = testPoint(
  pointId2,
  "TP-0002",
  "邮箱登录失败提示",
  "negative",
  "P0",
);
const points = [firstPoint, secondPoint];

const sourceContext = {
  batch_id: batchId,
  analysis_id: "analysis-1",
  document_id: "document-1",
  document_version_id: "document-version-1",
  clarification_revision: 2,
  context_schema_version: "1",
  context_sha256: "b".repeat(64),
  document_version_sha256: "c".repeat(64),
  modules: [
    {
      module_id: "module-login",
      module_key: "LOGIN",
      module_name: "账号登录模块",
      is_other: false,
    },
    {
      module_id: "module-other",
      module_key: "OTHER",
      module_name: "其他模块",
      is_other: true,
    },
  ],
  business_rules: [
    { rule_id: "RULE-LOGIN-01", rule_text: "用户可以使用邮箱登录。" },
  ],
  resolved_questions: [
    {
      question_id: "question-1",
      question_key: "LOGIN-IDENTIFIER",
      question_text: "登录标识是什么？",
      resolution_event_id: "event-1",
      resolution_revision: 2,
      resolution_text: "使用邮箱地址作为登录标识。",
    },
  ],
};

const version = {
  id: "version-1",
  test_point_id: pointId1,
  analysis_id: "analysis-1",
  module_id: "module-login",
  module_key: "LOGIN",
  module_name: "账号登录模块",
  is_other: false,
  version_no: 1,
  content: firstPoint.content,
  content_sha256: "d".repeat(64),
  change_source: "generated" as const,
  change_summary: null,
  created_by: "user-generator-1",
  created_at: "2026-12-01T00:00:00Z",
};

function renderPage(initialEntry = "/test-points") {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <TestPointCenterPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useAuthStore.getState().setAccessToken("test-point-center-token");
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [
        {
          id: organizationId,
          name: "测试组织",
          slug: "test-org",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    );
  vi.mocked(listProjects).mockResolvedValue({
    data: [project],
    meta: { request_id: "req-project" },
  });
  vi.mocked(listTestPointBatches).mockResolvedValue({
    data: [batch],
    meta: { request_id: "req-batch" },
  });
  vi.mocked(listBatchTestPoints).mockResolvedValue({
    data: points,
    meta: { request_id: "req-points" },
  });
  vi.mocked(getTestPointSourceContext).mockResolvedValue({
    data: sourceContext,
    meta: { request_id: "req-source" },
  });
  vi.mocked(listTestPointVersions).mockResolvedValue({
    data: [version],
    meta: { request_id: "req-versions" },
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useAuthStore.getState().clear();
});

describe("test point management workspace", () => {
  it("opens the batch selected by the task result deep link", async () => {
    /** 验证测试点中心按任务结果链接中的项目与生成批次定位工作区。 */
    const earlierBatch = { ...batch, id: "batch-earlier", batch_no: 2 };
    vi.mocked(listTestPointBatches).mockResolvedValue({
      data: [earlierBatch, batch],
      meta: { request_id: "req-batch-deep-link" },
    });

    renderPage(`/test-points?projectId=${projectId}&batchId=${batchId}`);

    await screen.findByRole("heading", { name: "邮箱登录成功" });
    expect(screen.getByLabelText("当前项目")).toHaveValue(projectId);
    expect(screen.getByLabelText("生成批次")).toHaveValue(batchId);
    expect(getTestPointSourceContext).toHaveBeenCalledWith(projectId, batchId);
    expect(listBatchTestPoints).toHaveBeenCalledWith(projectId, batchId);
  });

  it("filters test points by keyword, category and priority without changing the source list", async () => {
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "邮箱登录成功" }),
    ).toBeInTheDocument();
    expect(screen.getByText("显示 2 / 2 个测试点")).toBeInTheDocument();
    expect(screen.getAllByText(/账号登录模块/).length).toBeGreaterThan(0);

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索测试点" }), {
      target: { value: "TP-0002" },
    });

    expect(
      await screen.findByRole("heading", { name: "邮箱登录失败提示" }),
    ).toBeInTheDocument();
    expect(screen.getByText("显示 1 / 2 个测试点")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "按测试类别筛选" }), {
      target: { value: "negative" },
    });
    expect(screen.getByText("显示 1 / 2 个测试点")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "按优先级筛选" }), {
      target: { value: "P1" },
    });

    expect(screen.getByText(/没有符合当前搜索和筛选条件/)).toBeInTheDocument();
    expect(screen.getByText("显示 0 / 2 个测试点")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
    expect(
      await screen.findByRole("heading", { name: "邮箱登录成功" }),
    ).toBeInTheDocument();
    expect(screen.getByText("显示 2 / 2 个测试点")).toBeInTheDocument();
  });

  it("allows retrying frozen source context and version history independently", async () => {
    vi.mocked(getTestPointSourceContext)
      .mockRejectedValueOnce(new Error("source context unavailable"))
      .mockResolvedValueOnce({
        data: sourceContext,
        meta: { request_id: "req-source-retry" },
      });
    vi.mocked(listTestPointVersions)
      .mockRejectedValueOnce(new Error("version history unavailable"))
      .mockResolvedValueOnce({
        data: [version],
        meta: { request_id: "req-version-retry" },
      });

    renderPage();

    expect(
      await screen.findByRole("button", { name: "重试加载来源" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "重试加载版本历史" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "重试加载来源" }));
    expect(await screen.findByText("analysis-1")).toBeInTheDocument();
    expect(screen.getByText("冻结上下文 SHA-256")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "重试加载版本历史" }));
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: "重试加载版本历史" }),
      ).not.toBeInTheDocument();
    });
    const versionEntry = screen.getByRole("button", {
      name: /v1 · AI 生成/,
    });
    expect(versionEntry).toBeInTheDocument();
    fireEvent.click(versionEntry);
    expect(
      await screen.findByRole("heading", { name: "版本 v1（当前版本）" }),
    ).toBeInTheDocument();
    expect(screen.getByText("user-generator-1")).toBeInTheDocument();
    expect(screen.getByText("来源规则原文")).toBeInTheDocument();
    expect(
      screen.getAllByText("用户可以使用邮箱登录。").length,
    ).toBeGreaterThan(1);
    expect(
      screen.getAllByText("覆盖登录输入和结果反馈。").length,
    ).toBeGreaterThan(1);
    expect(screen.getByText("内容 SHA-256")).toBeInTheDocument();
  });

  it("saves an edited test point as a new immutable version", async () => {
    const editedPoint = {
      ...firstPoint,
      current_version_no: 2,
      content: { ...firstPoint.content, title: "邮箱登录成功（编辑后）" },
    };
    const editedVersion = {
      ...version,
      id: "version-2",
      version_no: 2,
      content: editedPoint.content,
      change_source: "user_edit" as const,
      change_summary: "补充登录成功路径",
      created_by: "user-1",
    };
    vi.mocked(updateTestPoint).mockResolvedValue({
      data: editedPoint,
      meta: { request_id: "req-edit" },
    });
    vi.mocked(listTestPointVersions)
      .mockResolvedValueOnce({
        data: [version],
        meta: { request_id: "req-versions-before-edit" },
      })
      .mockResolvedValue({
        data: [editedVersion, version],
        meta: { request_id: "req-versions-after-edit" },
      });

    renderPage();
    await screen.findByRole("heading", { name: "邮箱登录成功" });
    fireEvent.click(screen.getByRole("button", { name: "编辑测试点" }));
    fireEvent.change(screen.getByLabelText("测试点标题"), {
      target: { value: "邮箱登录成功（编辑后）" },
    });
    fireEvent.change(screen.getByLabelText("修改说明"), {
      target: { value: "补充登录成功路径" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存为新版本" }));

    await screen.findByRole("heading", { name: "邮箱登录成功（编辑后）" });
    expect(updateTestPoint).toHaveBeenCalledWith(projectId, pointId1, {
      expected_version_no: 1,
      content: {
        ...firstPoint.content,
        title: "邮箱登录成功（编辑后）",
      },
      change_summary: "补充登录成功路径",
    });
    expect(
      await screen.findByRole("button", { name: /v2 · 人工编辑 · 当前版本/ }),
    ).toBeInTheDocument();
  });

  it("shows server-side 422 validation errors without creating a version", async () => {
    vi.mocked(updateTestPoint).mockRejectedValue(
      new ApiError(
        "Edited TestPoint content failed server-side validation",
        422,
        "TEST_POINT_CONTENT_VALIDATION_FAILED",
      ),
    );

    renderPage();
    await screen.findByRole("heading", { name: "邮箱登录成功" });
    fireEvent.click(screen.getByRole("button", { name: "编辑测试点" }));
    fireEvent.change(screen.getByLabelText("测试点标题"), {
      target: { value: "非法修改内容" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存为新版本" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Edited TestPoint content failed server-side validation",
    );
    expect(listTestPointVersions).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("heading", { name: "邮箱登录成功" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("测试点标题")).toHaveValue("非法修改内容");
  });

  it("preserves the draft on 409, refreshes the server version and retries against it", async () => {
    const serverPoint = {
      ...firstPoint,
      current_version_no: 2,
      content: { ...firstPoint.content, title: "服务器已更新的标题" },
    };
    const retriedPoint = {
      ...serverPoint,
      current_version_no: 3,
      content: { ...serverPoint.content, title: "我的草稿（重试成功）" },
    };
    const serverVersion = {
      ...version,
      id: "version-2",
      version_no: 2,
      content: serverPoint.content,
      change_source: "user_edit" as const,
      change_summary: "另一位测试人员已更新",
    };
    const retriedVersion = {
      ...serverVersion,
      id: "version-3",
      version_no: 3,
      content: retriedPoint.content,
      change_summary: "基于最新版本重新提交",
    };
    vi.mocked(listBatchTestPoints)
      .mockResolvedValueOnce({
        data: points,
        meta: { request_id: "req-points-before-conflict" },
      })
      .mockResolvedValue({
        data: [serverPoint, secondPoint],
        meta: { request_id: "req-points-after-conflict" },
      });
    vi.mocked(listTestPointVersions)
      .mockResolvedValueOnce({
        data: [version],
        meta: { request_id: "req-versions-before-conflict" },
      })
      .mockResolvedValueOnce({
        data: [serverVersion, version],
        meta: { request_id: "req-versions-after-conflict" },
      })
      .mockResolvedValue({
        data: [retriedVersion, serverVersion, version],
        meta: { request_id: "req-versions-after-retry" },
      });
    vi.mocked(updateTestPoint)
      .mockRejectedValueOnce(
        new ApiError(
          "TestPoint version changed; refresh and retry",
          409,
          "RESOURCE_VERSION_CONFLICT",
        ),
      )
      .mockResolvedValueOnce({
        data: retriedPoint,
        meta: { request_id: "req-edit-retry" },
      });

    renderPage();
    await screen.findByRole("heading", { name: "邮箱登录成功" });
    fireEvent.click(screen.getByRole("button", { name: "编辑测试点" }));
    fireEvent.change(screen.getByLabelText("测试点标题"), {
      target: { value: "我的草稿（重试成功）" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存为新版本" }));

    expect(
      await screen.findByText("服务器最新标题：服务器已更新的标题"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("测试点标题")).toHaveValue(
      "我的草稿（重试成功）",
    );
    fireEvent.click(
      screen.getByRole("button", { name: "保留草稿并基于最新版本重试" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "保存为新版本" }));

    await screen.findByRole("heading", { name: "我的草稿（重试成功）" });
    expect(updateTestPoint).toHaveBeenCalledTimes(2);
    const retryCall = vi.mocked(updateTestPoint).mock.calls.at(1);
    expect(retryCall).toBeDefined();
    expect(retryCall?.[2]).toMatchObject({
      expected_version_no: 2,
      content: { title: "我的草稿（重试成功）" },
    });
    expect(
      await screen.findByRole("button", { name: /v3 · 人工编辑 · 当前版本/ }),
    ).toBeInTheDocument();
  });
});
