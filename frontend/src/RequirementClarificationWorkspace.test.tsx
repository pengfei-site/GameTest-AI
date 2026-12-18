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
import { RequirementClarificationWorkspace } from "./RequirementClarificationWorkspace";
import type {
  RequirementAnalysis,
  RequirementQuestion,
  RequirementReadinessBlocker,
} from "./requirementApi";

const projectId = "project-00000000-0000-4000-8000-000000000001";
const analysisId = "analysis-00000000-0000-4000-8000-000000000001";
const questionId = "question-00000000-0000-4000-8000-000000000001";
const moduleId = "module-00000000-0000-4000-8000-000000000001";

const analysis: RequirementAnalysis = {
  id: analysisId,
  document_version_id: "version-1",
  revision_no: 1,
  is_current: true,
  status: "succeeded",
  analysis_schema_version: "1.0",
  analysis_result: { summary: "退款规则分析" },
  analysis_sha256: "a".repeat(64),
  source_content_sha256: "b".repeat(64),
  clarification_revision: 2,
  created_at: "2026-12-18T00:00:00Z",
  finished_at: "2026-12-18T00:00:01Z",
};

const pendingQuestion: RequirementQuestion = {
  id: questionId,
  analysis_id: analysisId,
  module_id: moduleId,
  module_name: "退款模块",
  question_no: 1,
  question_key: "REFUND_ELIGIBILITY",
  question_text: "退款申请需要明确哪些可退款条件？",
  source_text: "用户可申请退款。",
  current_status: "pending",
  latest_event: null,
};

const confirmedEvent = {
  id: "event-1",
  question_id: questionId,
  analysis_id: analysisId,
  module_id: moduleId,
  module_name: "退款模块",
  action: "resolved" as const,
  resolution_text: "仅未发货订单可以申请退款。",
  comment: "产品确认",
  revision_no: 3,
  actor_user_id: "user-1",
  created_at: "2026-12-18T00:00:02Z",
};

function response(data: unknown, status = 200) {
  return new Response(
    JSON.stringify({ data, meta: { request_id: "req-clarification" } }),
    { status, headers: { "Content-Type": "application/json" } },
  );
}

function errorResponse(status: number, code: string, message: string) {
  return new Response(JSON.stringify({ error: { code, message } }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderWorkspace(selectedAnalysis: RequirementAnalysis = analysis) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <RequirementClarificationWorkspace
        projectId={projectId}
        analysis={selectedAnalysis}
      />
    </QueryClientProvider>,
  );
}

function readiness(
  canGenerate: boolean,
  revision: number,
  blockers: RequirementReadinessBlocker[] = [],
) {
  return {
    analysis_id: analysisId,
    can_generate_test_points: canGenerate,
    blockers,
    clarification_revision: revision,
  };
}

beforeEach(() => {
  useAuthStore.getState().setAccessToken("clarification-test-token");
  vi.stubGlobal("crypto", { randomUUID: () => "generation-idempotency-key" });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  useAuthStore.getState().clear();
});

describe("requirement clarification workspace", () => {
  it("loads question source and history, and blocks generation while unresolved", async () => {
    const blocker: RequirementReadinessBlocker = {
      code: "UNRESOLVED_QUESTIONS",
      message:
        "All clarification questions must be resolved before TestPoint generation",
      question_ids: [questionId],
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
        const url = String(input);
        if (url.endsWith("/questions")) return response([pendingQuestion]);
        if (url.endsWith("/generation-readiness")) {
          return response(readiness(false, 2, [blocker]));
        }
        if (url.endsWith("/events")) return response([]);
        throw new Error(`Unexpected request: ${url}`);
      });

    renderWorkspace();

    expect(
      await screen.findByRole("heading", {
        name: /退款申请需要明确哪些可退款条件/,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("用户可申请退款。")).toBeInTheDocument();
    expect(screen.getByText("所属模块：退款模块")).toBeInTheDocument();
    expect(screen.getByText("待确认")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "开始生成测试点" }),
    ).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "查看确认历史" }));
    expect(await screen.findByText("尚无确认记录。")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some((call) => String(call[0]).endsWith("/events")),
    ).toBe(true);
  });

  it("persists a resolution event and creates a test point batch with the latest revision", async () => {
    let currentQuestion = pendingQuestion;
    let currentReadiness = readiness(false, 2, [
      {
        code: "UNRESOLVED_QUESTIONS",
        message:
          "All clarification questions must be resolved before TestPoint generation",
        question_ids: [questionId],
      },
    ]);
    const events: (typeof confirmedEvent)[] = [];
    let resolutionRequest: Record<string, unknown> | undefined;
    let generationRequest: Record<string, unknown> | undefined;
    let generationHeaders: Headers | undefined;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/questions") && init?.method !== "POST") {
        return response([currentQuestion]);
      }
      if (url.endsWith("/generation-readiness")) {
        return response(currentReadiness);
      }
      if (url.endsWith("/events") && init?.method !== "POST") {
        return response(events);
      }
      if (url.endsWith("/resolution-events") && init?.method === "POST") {
        resolutionRequest = JSON.parse(String(init.body)) as Record<
          string,
          unknown
        >;
        events.push(confirmedEvent);
        currentQuestion = {
          ...pendingQuestion,
          current_status: "confirmed",
          latest_event: confirmedEvent,
        };
        currentReadiness = readiness(true, 3);
        return response(confirmedEvent, 201);
      }
      if (
        url.endsWith("/test-point-generation-batches") &&
        init?.method === "POST"
      ) {
        generationRequest = JSON.parse(String(init.body)) as Record<
          string,
          unknown
        >;
        generationHeaders = new Headers(init.headers);
        return response(
          {
            task_id: "task-generation-1",
            resource_type: "test_point_generation_batch",
            resource_id: "batch-generation-1",
            status: "queued",
            status_url: "/ai-tasks/task-generation-1",
            events_url: "/ai-tasks/task-generation-1/events",
          },
          202,
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    await screen.findByRole("heading", {
      name: /退款申请需要明确哪些可退款条件/,
    });
    fireEvent.change(screen.getByLabelText("确认说明"), {
      target: { value: "仅未发货订单可以申请退款。" },
    });
    fireEvent.change(screen.getByLabelText("确认备注"), {
      target: { value: "产品确认" },
    });
    fireEvent.click(screen.getByRole("button", { name: "提交确认记录" }));

    await waitFor(() => {
      expect(resolutionRequest).toEqual({
        action: "resolved",
        resolution_text: "仅未发货订单可以申请退款。",
        comment: "产品确认",
        expected_clarification_revision: 2,
      });
    });
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "开始生成测试点" }),
      ).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("button", { name: "查看确认历史" }));
    expect(await screen.findByText(/修订 3 · 确认/)).toBeInTheDocument();
    expect(screen.getAllByText(" · 所属模块：退款模块").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "开始生成测试点" }));
    expect(await screen.findByText("测试点生成任务已创建")).toBeInTheDocument();
    expect(generationRequest).toEqual({
      generation_profile: "default",
      options: {},
      expected_clarification_revision: 3,
    });
    expect(generationHeaders?.get("Idempotency-Key")).toBe(
      "generation-idempotency-key",
    );
    expect(screen.getByText("batch-generation-1")).toBeInTheDocument();
  });

  it("refreshes server state and reports a revision conflict instead of overwriting", async () => {
    let currentQuestion = pendingQuestion;
    let currentReadiness = readiness(false, 2, [
      {
        code: "UNRESOLVED_QUESTIONS",
        message: "Questions remain unresolved",
        question_ids: [questionId],
      },
    ]);
    let postCount = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/questions")) return response([currentQuestion]);
      if (url.endsWith("/generation-readiness")) {
        return response(currentReadiness);
      }
      if (url.endsWith("/resolution-events") && init?.method === "POST") {
        postCount += 1;
        currentQuestion = {
          ...pendingQuestion,
          current_status: "confirmed",
          latest_event: confirmedEvent,
        };
        currentReadiness = readiness(true, 3);
        return errorResponse(
          409,
          "CLARIFICATION_REVISION_CONFLICT",
          "Clarification revision changed",
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    await screen.findByRole("heading", {
      name: /退款申请需要明确哪些可退款条件/,
    });
    fireEvent.change(screen.getByLabelText("确认说明"), {
      target: { value: "仅未发货订单可以申请退款。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "提交确认记录" }));

    expect(
      await screen.findByText(
        "确认记录已被其他人更新。页面已刷新最新状态，请核对后重新提交。",
      ),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("已确认")).toBeInTheDocument());
    expect(postCount).toBe(1);
    expect(
      screen.getByRole("button", { name: "开始生成测试点" }),
    ).toBeEnabled();
  });

  it("reopens a confirmed question and restores the readiness blocker", async () => {
    let currentQuestion: RequirementQuestion = {
      ...pendingQuestion,
      current_status: "confirmed",
      latest_event: confirmedEvent,
    };
    let currentReadiness = readiness(true, 3);
    let requestBody: Record<string, unknown> | undefined;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/questions")) return response([currentQuestion]);
      if (url.endsWith("/generation-readiness")) {
        return response(currentReadiness);
      }
      if (url.endsWith("/resolution-events") && init?.method === "POST") {
        requestBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        currentQuestion = {
          ...pendingQuestion,
          current_status: "pending",
          latest_event: {
            ...confirmedEvent,
            id: "event-reopened",
            action: "reopened",
            resolution_text: null,
            revision_no: 4,
          },
        };
        currentReadiness = readiness(false, 4, [
          {
            code: "UNRESOLVED_QUESTIONS",
            message:
              "All clarification questions must be resolved before TestPoint generation",
            question_ids: [questionId],
          },
        ]);
        return response(currentQuestion.latest_event, 201);
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    await screen.findByRole("heading", {
      name: /退款申请需要明确哪些可退款条件/,
    });
    fireEvent.change(screen.getByLabelText("确认操作"), {
      target: { value: "reopened" },
    });
    fireEvent.click(screen.getByRole("button", { name: "提交确认记录" }));

    await waitFor(() => {
      expect(requestBody).toEqual({
        action: "reopened",
        resolution_text: null,
        comment: null,
        expected_clarification_revision: 3,
      });
    });
    expect(await screen.findByText("待确认")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "开始生成测试点" }),
    ).toBeDisabled();
  });
  it("allows generation when there are no clarification questions", async () => {
    let generationRequest: Record<string, unknown> | undefined;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/questions")) return response([]);
      if (url.endsWith("/generation-readiness")) {
        return response(readiness(true, 5));
      }
      if (
        url.endsWith("/test-point-generation-batches") &&
        init?.method === "POST"
      ) {
        generationRequest = JSON.parse(String(init.body)) as Record<
          string,
          unknown
        >;
        return response(
          {
            task_id: "task-empty-questions",
            resource_type: "test_point_generation_batch",
            resource_id: "batch-empty-questions",
            status: "queued",
            status_url: "/ai-tasks/task-empty-questions",
            events_url: "/ai-tasks/task-empty-questions/events",
          },
          202,
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    expect(
      await screen.findByText("本次分析没有待确认问题。"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "开始生成测试点" }));
    expect(await screen.findByText("测试点生成任务已创建")).toBeInTheDocument();
    expect(generationRequest).toEqual({
      generation_profile: "default",
      options: {},
      expected_clarification_revision: 5,
    });
  });

  it("shows permission failures and keeps generation disabled", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/questions")) return response([]);
      if (url.endsWith("/generation-readiness")) {
        return errorResponse(403, "FORBIDDEN", "Permission denied");
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    expect(
      await screen.findByText("当前账号没有确认需求或生成测试点的权限。"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "开始生成测试点" }),
    ).toBeDisabled();
  });

  it("refreshes readiness when generation loses a revision race", async () => {
    let currentReadiness = readiness(true, 3);
    let generationRevision: unknown;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/questions")) {
        return response([
          {
            ...pendingQuestion,
            current_status: "confirmed",
            latest_event: confirmedEvent,
          },
        ]);
      }
      if (url.endsWith("/generation-readiness")) {
        return response(currentReadiness);
      }
      if (
        url.endsWith("/test-point-generation-batches") &&
        init?.method === "POST"
      ) {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        generationRevision = body.expected_clarification_revision;
        currentReadiness = readiness(false, 4, [
          {
            code: "UNRESOLVED_QUESTIONS",
            message: "A question was reopened before generation",
            question_ids: [questionId],
          },
        ]);
        return errorResponse(
          409,
          "CLARIFICATION_REVISION_CONFLICT",
          "Clarification revision changed",
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderWorkspace();
    await screen.findByText("当前需求分析已满足测试点生成条件。");
    fireEvent.click(screen.getByRole("button", { name: "开始生成测试点" }));
    expect(
      await screen.findByText(
        "需求确认状态已变化。页面已刷新准入状态，请核对后重新发起生成。",
      ),
    ).toBeInTheDocument();
    expect(generationRevision).toBe(3);
    expect(
      screen.getByRole("button", { name: "开始生成测试点" }),
    ).toBeDisabled();
    expect(
      screen.getByText(/A question was reopened before generation/),
    ).toBeInTheDocument();
  });

  it("does not render the clarification workspace before analysis succeeds", () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    renderWorkspace({ ...analysis, status: "running" });
    expect(
      screen.queryByRole("heading", { name: "需求确认工作区" }),
    ).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it.each([
    {
      status: 401,
      code: "UNAUTHENTICATED",
      message: "Authentication required",
      expected: "登录状态已失效，请重新登录。",
    },
    {
      status: 404,
      code: "NOT_FOUND",
      message: "Requirement question not found",
      expected: "需求分析或问题记录不存在，请刷新页面。",
    },
    {
      status: 422,
      code: "VALIDATION_ERROR",
      message: "Resolution text is too vague",
      expected: "Resolution text is too vague",
    },
  ])(
    "shows a clear ${status} response when saving a clarification",
    async ({ status, code, message, expected }) => {
      vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.endsWith("/questions")) return response([pendingQuestion]);
        if (url.endsWith("/generation-readiness")) {
          return response(readiness(true, 2));
        }
        if (url.endsWith("/resolution-events") && init?.method === "POST") {
          return errorResponse(status, code, message);
        }
        throw new Error(`Unexpected request: ${url}`);
      });

      renderWorkspace();
      await screen.findByRole("heading", {
        name: /退款申请需要明确哪些可退款条件/,
      });
      fireEvent.change(screen.getByLabelText("确认说明"), {
        target: { value: "仅未发货订单可以申请退款。" },
      });
      fireEvent.click(screen.getByRole("button", { name: "提交确认记录" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(expected);
      expect(
        screen.getByRole("button", { name: "开始生成测试点" }),
      ).toBeEnabled();
    },
  );
});
