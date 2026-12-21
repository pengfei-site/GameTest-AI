import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TestCaseCenterPage } from "./TestCaseCenterPage";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import { listTestPointBatches } from "./testPointApi";
import {
  createTestCaseGenerationBatch,
  exportTestCaseBatch,
  getTestCase,
  getTestCaseBatch,
  getTestCaseItem,
  listGeneratedTestCases,
  listTestCaseBatches,
  listTestCaseItems,
  listTestCaseVersions,
} from "./testCaseApi";

vi.mock("./projectApi", () => ({ listProjects: vi.fn() }));
vi.mock("./testPointApi", () => ({ listTestPointBatches: vi.fn() }));
vi.mock("./testCaseApi", () => ({
  getTestCase: vi.fn(),
  getTestCaseBatch: vi.fn(),
  getTestCaseItem: vi.fn(),
  listGeneratedTestCases: vi.fn(),
  listTestCaseBatches: vi.fn(),
  listTestCaseItems: vi.fn(),
  listTestCaseVersions: vi.fn(),
  createTestCaseGenerationBatch: vi.fn(),
  exportTestCaseBatch: vi.fn(),
  updateTestCase: vi.fn(),
}));

const batch = {
  id: "tc-batch-1",
  project_id: "project-1",
  source_test_point_batch_id: "tp-batch-1",
  ai_task_id: "task-1",
  batch_no: 1,
  status: "succeeded",
  prompt_version_id: "prompt-1",
  model_config_id: "model-1",
  requested_by: "user-1",
  started_at: "2026-12-18T10:00:00Z",
  finished_at: "2026-12-18T10:01:00Z",
  result_summary: { generated_count: 1 },
  created_at: "2026-12-18T09:59:00Z",
  updated_at: "2026-12-18T10:01:00Z",
};

const content = {
  title: "支付流程测试用例",
  objective: "验证用户能够完成支付",
  preconditions: ["用户已登录"],
  steps: [
    { step_no: 1, action: "进入支付页面", expected_result: "显示支付页面" },
    { step_no: 2, action: "点击确认支付", expected_result: "显示支付成功" },
  ],
  postconditions: ["订单状态为已支付"],
  priority: "P1",
  test_data: { order_id: "ORDER-001" },
};

const testCase = {
  id: "case-1",
  analysis_id: "analysis-1",
  module_id: "module-1",
  module_key: "M-001",
  module_name: "账号登录模块",
  is_other: false,
  project_id: "project-1",
  test_case_generation_batch_id: "tc-batch-1",
  generation_item_id: "item-1",
  test_point_snapshot_id: "snapshot-1",
  case_key: "TC-0001",
  current_version_id: "case-version-1",
  current_version_no: 1,
  current_content: content,
  status: "active",
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

const item = {
  id: "item-1",
  test_case_generation_batch_id: "tc-batch-1",
  test_point_snapshot_id: "snapshot-1",
  source_snapshot: {
    id: "snapshot-1",
    analysis_id: "analysis-1",
    module_id: "module-1",
    module_key: "M-001",
    module_name: "账号登录模块",
    is_other: false,
    source_test_point_batch_id: "tp-batch-1",
    source_test_point_id: "point-1",
    source_test_point_version_id: "point-version-2",
    point_key: "TP-0001",
    content_snapshot: { point_id: "P-001", title: "支付按钮" },
    content_sha256: "a".repeat(64),
    created_at: "2026-12-18T10:00:00Z",
  },
  status: "succeeded",
  generated_count: 1,
  validation_summary: { passed: true },
  error_code: null,
  error_message: null,
  started_at: "2026-12-18T10:00:00Z",
  finished_at: "2026-12-18T10:00:01Z",
  created_at: "2026-12-18T10:00:00Z",
};

const version = {
  id: "case-version-1",
  analysis_id: "analysis-1",
  module_id: "module-1",
  module_key: "M-001",
  module_name: "账号登录模块",
  is_other: false,
  test_case_id: "case-1",
  version_no: 1,
  content,
  content_sha256: "b".repeat(64),
  change_source: "generated",
  change_summary: null,
  created_by: "user-1",
  created_at: "2026-12-18T10:00:00Z",
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <TestCaseCenterPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [
        {
          id: "org-1",
          name: "Test Org",
          slug: "test-org",
          status: "active",
          created_at: "2026-12-18T00:00:00Z",
        },
      ],
    );
  useAuthStore.getState().selectOrganization("org-1");
  vi.mocked(createTestCaseGenerationBatch).mockReset();
  vi.mocked(listProjects).mockResolvedValue({
    data: [{ id: "project-1", name: "测试项目", key: "TEST" }],
    meta: { request_id: "req-1" },
  } as never);
  vi.mocked(listTestPointBatches).mockResolvedValue({
    data: [
      {
        id: "tp-batch-1",
        project_id: "project-1",
        analysis_id: "analysis-1",
        document_id: "document-1",
        document_version_id: "document-version-1",
        ai_task_id: "tp-task-1",
        batch_no: 3,
        status: "succeeded",
        clarification_revision: 1,
        context_schema_version: "v1",
        context_sha256: "c".repeat(64),
        result_summary: {},
        created_at: "2026-12-18T09:00:00Z",
        finished_at: "2026-12-18T09:01:00Z",
      },
    ],
    meta: { request_id: "req-2" },
  } as never);
  vi.mocked(listTestCaseBatches).mockResolvedValue({
    data: [batch],
    meta: { request_id: "req-3" },
  } as never);
  vi.mocked(getTestCaseBatch).mockResolvedValue({
    data: { ...batch, can_export: true },
    meta: { request_id: "req-4" },
  } as never);
  vi.mocked(listTestCaseItems).mockResolvedValue({
    data: [item],
    meta: { request_id: "req-5" },
  } as never);
  vi.mocked(listGeneratedTestCases).mockResolvedValue({
    data: [testCase],
    meta: { request_id: "req-6" },
  } as never);
  vi.mocked(getTestCase).mockResolvedValue({
    data: testCase,
    meta: { request_id: "req-7" },
  } as never);
  vi.mocked(getTestCaseItem).mockResolvedValue({
    data: item,
    meta: { request_id: "req-8" },
  } as never);
  vi.mocked(listTestCaseVersions).mockResolvedValue({
    data: [version],
    meta: { request_id: "req-9" },
  } as never);
});

afterEach(() => {
  cleanup();
  useAuthStore.getState().clear();
  vi.clearAllMocks();
});

describe("TestCaseCenterPage", () => {
  it("shows generated cases and preserves each step's expected result as a separate field", async () => {
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "测试用例中心" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "支付流程测试用例" }),
    ).toBeInTheDocument();
    expect(screen.getByText("进入支付页面")).toBeInTheDocument();
    expect(screen.getByText("显示支付页面")).toBeInTheDocument();
    expect(screen.getByText("点击确认支付")).toBeInTheDocument();
    expect(screen.getByText("显示支付成功")).toBeInTheDocument();
    expect(screen.getAllByText(/TC-0001/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("所属模块：账号登录模块（M-001）")).toHaveLength(
      2,
    );
    expect(
      screen.getByText("版本归属模块：账号登录模块（M-001）"),
    ).toBeInTheDocument();
  });

  it("shows the batch item and its immutable source snapshot trace", async () => {
    renderPage();

    expect((await screen.findAllByText(/TP-0001/)).length).toBeGreaterThan(1);
    expect(await screen.findByText(/生成 1 条/)).toBeInTheDocument();
    expect(screen.getByText(/TP-0001 · 账号登录模块/)).toBeInTheDocument();
  });

  it("opens a test-case generation batch from the task-center deep link", async () => {
    const deepLinkedBatch = {
      ...batch,
      id: "tc-batch-from-task",
      batch_no: 7,
      ai_task_id: "task-from-task-center",
    };
    vi.mocked(getTestCaseBatch).mockResolvedValueOnce({
      data: deepLinkedBatch,
      meta: { request_id: "deep-link-request" },
    } as never);
    window.history.pushState(
      {},
      "",
      "/test-cases?projectId=project-1&batchId=tc-batch-from-task",
    );

    renderPage();

    await vi.waitFor(() => {
      expect(getTestCaseBatch).toHaveBeenCalledWith(
        "project-1",
        "tc-batch-from-task",
      );
      expect(listGeneratedTestCases).toHaveBeenCalledWith(
        "project-1",
        "tc-batch-from-task",
        1,
        20,
      );
    });
  });

  it("reuses one idempotency key when the same generation intent is retried", async () => {
    vi.mocked(createTestCaseGenerationBatch)
      .mockRejectedValueOnce(new Error("temporary network failure"))
      .mockResolvedValueOnce({
        data: {
          task_id: "task-2",
          resource_type: "test_case_generation_batch",
          resource_id: "tc-batch-2",
          status: "queued",
          status_url: "/api/v1/ai-tasks/task-2",
          events_url: "/api/v1/ai-tasks/task-2/events",
        },
        meta: { request_id: "req-10" },
      } as never);
    renderPage();

    await screen.findByRole("option", { name: /TP Batch #3/ });
    const generateButton = await screen.findByRole("button", {
      name: "生成测试用例",
    });
    fireEvent.click(generateButton);
    expect(
      await screen.findByText("temporary network failure"),
    ).toBeInTheDocument();
    fireEvent.click(generateButton);

    await vi.waitFor(() =>
      expect(createTestCaseGenerationBatch).toHaveBeenCalledTimes(2),
    );
    const calls = vi.mocked(createTestCaseGenerationBatch).mock.calls;
    expect(calls[1]?.[3]).toBe(calls[0]?.[3]);
  });
});

describe("TestCaseCenterPage XLSX export", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/test-cases");
  });

  it("shows export for authorized users and starts a download", async () => {
    vi.mocked(exportTestCaseBatch).mockResolvedValue(undefined);
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: "导出 XLSX" }),
    );
    await waitFor(() =>
      expect(exportTestCaseBatch).toHaveBeenCalledWith(
        "project-1",
        "tc-batch-1",
      ),
    );
  });

  it("hides export when the user lacks export permission", async () => {
    vi.mocked(getTestCaseBatch).mockResolvedValueOnce({
      data: { ...batch, can_export: false },
      meta: { request_id: "no-export-permission" },
    } as never);
    renderPage();
    await screen.findByRole("heading", { name: "批次执行摘要" });
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "导出 XLSX" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("hides export while the generation batch is still running", async () => {
    vi.mocked(getTestCaseBatch).mockResolvedValueOnce({
      data: { ...batch, status: "running" },
      meta: { request_id: "batch-running" },
    } as never);
    renderPage();
    await screen.findByRole("heading", { name: "批次执行摘要" });
    expect(
      screen.queryByRole("button", { name: "导出 XLSX" }),
    ).not.toBeInTheDocument();
  });

  it("shows a readable error when export fails", async () => {
    vi.mocked(exportTestCaseBatch).mockRejectedValueOnce(
      new Error("导出文件超出大小限制"),
    );
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "导出 XLSX" }));
    expect(
      await screen.findByText("导出文件超出大小限制"),
    ).toBeInTheDocument();
  });
});
