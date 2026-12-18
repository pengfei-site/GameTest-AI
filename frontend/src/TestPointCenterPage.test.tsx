import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "./authStore";
import { TestPointCenterPage } from "./TestPointCenterPage";
import {
  getTestPointSourceContext,
  listBatchTestPoints,
  listTestPointBatches,
  listTestPointVersions,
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
const points = [
  firstPoint,
  testPoint(pointId2, "TP-0002", "邮箱登录失败提示", "negative", "P0"),
];

const sourceContext = {
  batch_id: batchId,
  analysis_id: "analysis-1",
  document_id: "document-1",
  document_version_id: "document-version-1",
  clarification_revision: 2,
  context_schema_version: "1",
  context_sha256: "b".repeat(64),
  document_version_sha256: "c".repeat(64),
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
  version_no: 1,
  content: firstPoint.content,
  content_sha256: "d".repeat(64),
  change_source: "generated" as const,
  change_summary: null,
  created_by: "user-generator-1",
  created_at: "2026-12-01T00:00:00Z",
};

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestPointCenterPage />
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
  it("filters test points by keyword, category and priority without changing the source list", async () => {
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "邮箱登录成功" }),
    ).toBeInTheDocument();
    expect(screen.getByText("显示 2 / 2 个测试点")).toBeInTheDocument();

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
});
