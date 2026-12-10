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
import { useAuthStore } from "./authStore";
import { TestPointsPage } from "./TestPointsPage";

const mocks = vi.hoisted(() => ({
  listProjects: vi.fn(),
  listRequirementDocuments: vi.fn(),
  listRequirementAnalyses: vi.fn(),
  getTestPointReadiness: vi.fn(),
  createTestPointGenerationBatch: vi.fn(),
  listTestPointGenerationBatches: vi.fn(),
  getTestPointGenerationBatch: vi.fn(),
  listTestPoints: vi.fn(),
  getTestPoint: vi.fn(),
  listTestPointVersions: vi.fn(),
  updateTestPoint: vi.fn(),
  getProjectTask: vi.fn(),
}));

vi.mock("./projectApi", () => ({ listProjects: mocks.listProjects }));
vi.mock("./requirementApi", () => ({
  listRequirementDocuments: mocks.listRequirementDocuments,
  listRequirementAnalyses: mocks.listRequirementAnalyses,
}));
vi.mock("./testPointApi", () => ({
  getTestPointReadiness: mocks.getTestPointReadiness,
  createTestPointGenerationBatch: mocks.createTestPointGenerationBatch,
  listTestPointGenerationBatches: mocks.listTestPointGenerationBatches,
  getTestPointGenerationBatch: mocks.getTestPointGenerationBatch,
  listTestPoints: mocks.listTestPoints,
  getTestPoint: mocks.getTestPoint,
  listTestPointVersions: mocks.listTestPointVersions,
  updateTestPoint: mocks.updateTestPoint,
  getProjectTask: mocks.getProjectTask,
}));

const organizationId = "org-00000000-0000-4000-8000-000000000001";
const projectId = "project-00000000-0000-4000-8000-000000000001";
const documentId = "document-00000000-0000-4000-8000-000000000001";
const analysisId = "analysis-00000000-0000-4000-8000-000000000001";
const batchId = "batch-00000000-0000-4000-8000-000000000001";

function envelope<T>(data: T) {
  return { data, meta: { request_id: "req-test" } };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/test-points"]}>
        <TestPointsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** 为测试点工作区准备组织、项目、需求文档和分析修订的 API 响应。 */
function setupBaseQueries() {
  mocks.listProjects.mockResolvedValue(
    envelope([
      {
        id: projectId,
        name: "移动端重构",
        key: "MOBILE",
        organization_id: organizationId,
      },
    ]),
  );
  mocks.listRequirementDocuments.mockResolvedValue(
    envelope([{ id: documentId, title: "登录需求", status: "active" }]),
  );
  mocks.listRequirementAnalyses.mockResolvedValue(
    envelope([
      { id: analysisId, revision_no: 3, is_current: true, status: "succeeded" },
    ]),
  );
  mocks.listTestPointGenerationBatches.mockResolvedValue(envelope([]));
  mocks.listTestPoints.mockResolvedValue(envelope([]));
  mocks.listTestPointVersions.mockResolvedValue(envelope([]));
}

/** 选择项目、需求文档和分析修订，使页面进入指定分析的生成准入状态。 */
async function selectAnalysis() {
  const projectOption = await screen.findByRole("option", {
    name: /移动端重构/,
  });
  fireEvent.change(screen.getByRole("combobox", { name: "项目" }), {
    target: { value: projectOption.getAttribute("value") },
  });
  await screen.findByRole("option", { name: "登录需求" });
  fireEvent.change(screen.getByRole("combobox", { name: "需求文档" }), {
    target: { value: documentId },
  });
  await screen.findByRole("option", { name: /修订 3/ });
  fireEvent.change(screen.getByRole("combobox", { name: "需求分析" }), {
    target: { value: analysisId },
  });
}

beforeEach(() => {
  vi.clearAllMocks();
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
          created_at: "2026-12-01T00:00:00Z",
        },
      ],
    );
  setupBaseQueries();
});

afterEach(() => {
  cleanup();
  useAuthStore.getState().clear();
});

describe("TestPointsPage", () => {
  /** 未解决问题时展示服务端门禁原因，并禁止发起测试点生成。 */
  async function blocksGenerationUntilQuestionsAreResolved() {
    mocks.getTestPointReadiness.mockResolvedValue(
      envelope({
        analysis_id: analysisId,
        can_generate_test_points: false,
        blockers: [
          {
            code: "UNRESOLVED_QUESTIONS",
            message:
              "All clarification questions must be resolved before TestPoint generation",
            question_ids: ["question-1"],
          },
        ],
        clarification_revision: 7,
      }),
    );
    renderPage();
    await selectAnalysis();
    expect(await screen.findByText("UNRESOLVED_QUESTIONS")).toBeInTheDocument();
    expect(screen.getByText("澄清聚合修订号：7")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "生成测试点" })).toBeDisabled();
    expect(mocks.createTestPointGenerationBatch).not.toHaveBeenCalled();
  }

  /** 门禁通过时以当前聚合 revision 和安全幂等键提交生成任务。 */
  async function submitsGenerationWithRevisionAndIdempotencyKey() {
    mocks.getTestPointReadiness.mockResolvedValue(
      envelope({
        analysis_id: analysisId,
        can_generate_test_points: true,
        blockers: [],
        clarification_revision: 9,
      }),
    );
    mocks.createTestPointGenerationBatch
      .mockRejectedValueOnce(new Error("network error"))
      .mockResolvedValueOnce(
        envelope({
          task_id: "task-1",
          resource_type: "test_point_generation_batch",
          resource_id: batchId,
          status: "queued",
          status_url: "/api/v1/ai-tasks/task-1",
          events_url: "/api/v1/ai-tasks/task-1/events",
        }),
      );
    mocks.getTestPointGenerationBatch.mockResolvedValue(
      envelope({
        id: batchId,
        project_id: projectId,
        ai_task_id: "task-1",
        batch_no: 1,
        status: "queued",
        clarification_revision: 9,
        context_sha256: "a".repeat(64),
        result_summary: {},
        created_at: "2026-12-11T00:00:00Z",
      }),
    );
    mocks.getProjectTask.mockResolvedValue(
      envelope({
        id: "task-1",
        status: "queued",
        progress: { current: 0, total: 1 },
      }),
    );
    renderPage();
    await selectAnalysis();
    const generateButton = await screen.findByRole("button", {
      name: "生成测试点",
    });
    fireEvent.click(generateButton);
    expect(await screen.findByText("network error")).toBeInTheDocument();
    fireEvent.click(generateButton);
    await waitFor(() =>
      expect(mocks.createTestPointGenerationBatch).toHaveBeenCalledTimes(2),
    );
    const firstCall = mocks.createTestPointGenerationBatch.mock.calls[0];
    const retryCall = mocks.createTestPointGenerationBatch.mock.calls[1];
    expect(firstCall).toBeDefined();
    expect(retryCall).toBeDefined();
    if (!firstCall || !retryCall) throw new Error("生成请求未记录完整调用参数");
    const [sentProjectId, sentAnalysisId, payload, idempotencyKey] = firstCall;
    expect(retryCall[3]).toBe(idempotencyKey);
    expect(sentProjectId).toBe(projectId);
    expect(sentAnalysisId).toBe(analysisId);
    expect(payload).toMatchObject({
      generation_profile: "default",
      expected_clarification_revision: 9,
      options: { include_boundary_cases: true, include_negative_cases: true },
    });
    expect(idempotencyKey).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(
      await screen.findByText("生成任务正在执行，页面会自动刷新批次状态。"),
    ).toBeInTheDocument();
  }

  it(
    "blocks generation until clarification questions are resolved",
    blocksGenerationUntilQuestionsAreResolved,
  );
  it(
    "submits generation with the current revision and a secure idempotency key",
    submitsGenerationWithRevisionAndIdempotencyKey,
  );
});
