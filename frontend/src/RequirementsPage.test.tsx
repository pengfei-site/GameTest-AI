import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { RequirementsPage } from "./RequirementsPage";

const organizationId = "org-00000000-0000-4000-8000-000000000001";
const projectId = "project-00000000-0000-4000-8000-000000000001";
const documentId = "document-00000000-0000-4000-8000-000000000001";

const project = {
  id: projectId,
  organization_id: organizationId,
  name: "移动端重构",
  key: "MOBILE_V2",
  description: null,
  status: "active",
  created_by: "user-1",
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  deleted_at: null,
  deleted_previous_status: null,
};

const document = {
  id: documentId,
  title: "登录需求",
  description: "登录与会话需求",
  status: "active",
  created_at: "2026-12-01T00:00:00Z",
};

const version = {
  id: "version-00000000-0000-4000-8000-000000000001",
  version_no: 1,
  original_filename: "login-requirements.txt",
  content_type: "text/plain",
  extracted_text: "用户可以使用邮箱登录。",
  content_sha256: "a".repeat(64),
  parse_status: "succeeded",
  created_at: "2026-12-01T00:00:00Z",
};

const previousVersion = {
  ...version,
  id: "version-00000000-0000-4000-8000-000000000000",
  version_no: 1,
  original_filename: "login-requirements-v1.txt",
  extracted_text: "旧版正文：仅支持密码登录。",
  content_sha256: "b".repeat(64),
};

const latestVersion = {
  ...version,
  id: "version-00000000-0000-4000-8000-000000000002",
  version_no: 2,
  original_filename: "login-requirements-v2.txt",
  extracted_text: "新版正文：支持邮箱与密码登录。",
  content_sha256: "c".repeat(64),
};

function response(data: unknown, status = 200) {
  return new Response(
    JSON.stringify({ data, meta: { request_id: "req-test" } }),
    { status, headers: { "Content-Type": "application/json" } },
  );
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
      <MemoryRouter initialEntries={["/requirements"]}>
        <Routes>
          <Route path="/requirements" element={<RequirementsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useAuthStore.getState().setAccessToken("requirements-test-token");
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
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useAuthStore.getState().clear();
  vi.unstubAllGlobals();
});

describe("requirement document management", () => {
  it("creates a requirement document and appends its first immutable version", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response([project]))
      .mockResolvedValueOnce(response([]))
      .mockResolvedValueOnce(response(document, 201))
      .mockResolvedValueOnce(response([document]))
      .mockResolvedValueOnce(response([]))
      .mockResolvedValueOnce(response(version, 201))
      .mockResolvedValueOnce(response([version]));

    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "创建第一个需求文档" }),
    );
    fireEvent.change(screen.getByLabelText("文档标题"), {
      target: { value: "登录需求" },
    });
    fireEvent.change(screen.getByLabelText("文档说明"), {
      target: { value: "登录与会话需求" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建文档" }));

    expect(
      await screen.findByRole("heading", { name: "登录需求" }),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("来源文件名（选填）"), {
      target: { value: "login-requirements.txt" },
    });
    fireEvent.change(screen.getByLabelText("需求正文"), {
      target: { value: "用户可以使用邮箱登录。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存为新版本" }));

    expect(await screen.findByText("版本 1")).toBeInTheDocument();

    const createDocumentCall = fetchMock.mock.calls.find(
      (call) =>
        call[1]?.method === "POST" &&
        String(call[0]).endsWith("/requirement-documents"),
    );
    expect(createDocumentCall).toBeDefined();
    expect(JSON.parse(String(createDocumentCall?.[1]?.body))).toEqual({
      title: "登录需求",
      description: "登录与会话需求",
    });

    const createVersionCall = fetchMock.mock.calls.find(
      (call) =>
        call[1]?.method === "POST" && String(call[0]).endsWith("/versions"),
    );
    expect(createVersionCall).toBeDefined();
    expect(JSON.parse(String(createVersionCall?.[1]?.body))).toEqual({
      extracted_text: "用户可以使用邮箱登录。",
      original_filename: "login-requirements.txt",
      content_type: "text/plain",
      parser_name: "manual-entry",
      parser_version: "1",
      parse_metadata: { source: "web-editor" },
    });
  });

  it("previews the newest immutable version and allows reading older versions", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response([project]))
      .mockResolvedValueOnce(response([document]))
      .mockResolvedValueOnce(response([latestVersion, previousVersion]));

    renderPage();

    expect(
      await screen.findByText("新版正文：支持邮箱与密码登录。"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /版本 1/ }));

    expect(
      await screen.findByText("旧版正文：仅支持密码登录。"),
    ).toBeInTheDocument();
    expect(screen.getByText("b".repeat(64))).toBeInTheDocument();
  });

  it("loads project-scoped requirement documents and their version history", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response([project]))
      .mockResolvedValueOnce(response([document]))
      .mockResolvedValueOnce(response([version]));

    renderPage();

    expect(
      await screen.findByRole("heading", { name: "登录需求" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("版本 1")).toBeInTheDocument();
    expect(
      screen
        .getByLabelText("需求所属项目")
        .closest(".requirement-context-panel"),
    ).not.toBeNull();
    expect(
      screen
        .getByLabelText("当前需求文档")
        .closest(".requirement-document-context"),
    ).not.toBeNull();
    expect(
      screen.getByRole("region", { name: "需求文档版本与内容" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(fetchMock.mock.calls[1]?.[0]).toContain(
      `/projects/${projectId}/requirement-documents`,
    );
    expect(fetchMock.mock.calls[2]?.[0]).toContain(
      `/projects/${projectId}/requirement-documents/${documentId}/versions`,
    );
  });

  it("creates an idempotent analysis task for the selected parsed version", async () => {
    const promptId = "prompt-00000000-0000-4000-8000-000000000001";
    const promptVersionId =
      "prompt-version-00000000-0000-4000-8000-000000000001";
    const modelId = "model-00000000-0000-4000-8000-000000000001";
    const analysisId = "analysis-00000000-0000-4000-8000-000000000001";
    const analysis = {
      id: analysisId,
      document_version_id: version.id,
      revision_no: 1,
      is_current: true,
      status: "queued",
      analysis_schema_version: "1.0",
      analysis_result: null,
      analysis_sha256: null,
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-09T00:00:00Z",
      finished_at: null,
    };
    let analyses: (typeof analysis)[] = [];

    vi.stubGlobal("crypto", {
      getRandomValues: (bytes: Uint8Array) => {
        bytes.fill(1);
        return bytes;
      },
    });
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.includes(`/organizations/${organizationId}/projects?`)) {
          return response([project]);
        }
        if (url.endsWith(`/projects/${projectId}/requirement-documents`)) {
          return response([document]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/versions`,
          ) &&
          init?.method !== "POST"
        ) {
          return response([version]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/providers`)) {
          return response([
            { id: "provider-1", status: "active", credential_configured: true },
          ]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/models`)) {
          return response([
            {
              id: modelId,
              provider_config_id: "provider-1",
              model_code: "test-model",
              display_name: "测试模型",
              is_enabled: true,
            },
          ]);
        }
        if (url.endsWith(`/organizations/${organizationId}/prompts`)) {
          return response([
            {
              id: promptId,
              code: "requirement-analysis",
              name: "需求分析模板",
              business_type: "requirement_analysis",
              is_enabled: true,
            },
          ]);
        }
        if (
          url.endsWith(
            `/organizations/${organizationId}/prompts/${promptId}/versions`,
          )
        ) {
          return response([
            {
              id: "legacy-e2e-prompt-version",
              prompt_template_id: promptId,
              version_no: 2,
              requirement_analysis_1_0_compatible: false,
            },
            {
              id: promptVersionId,
              prompt_template_id: promptId,
              version_no: 1,
              requirement_analysis_1_0_compatible: true,
            },
          ]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
          )
        ) {
          return response(analyses);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/versions/${version.id}/analysis-tasks`,
          ) &&
          init?.method === "POST"
        ) {
          analyses = [analysis];
          return response(
            {
              analysis,
              task: {
                id: "task-1",
                task_type: "requirement_analysis",
                status: "queued",
                business_type: "requirement_analysis",
                business_id: analysisId,
                created_at: analysis.created_at,
              },
            },
            202,
          );
        }
        throw new Error(`Unexpected request: ${url}`);
      });

    renderPage();
    await screen.findByText("用户可以使用邮箱登录。");
    fireEvent.click(screen.getByRole("button", { name: "打开分析工作区" }));

    await waitFor(() => {
      expect(screen.getByLabelText("需求分析 AI 模型")).toHaveValue(modelId);
      expect(screen.getByLabelText("需求分析 Prompt 模板")).toHaveValue(
        promptId,
      );
      expect(screen.getByLabelText("需求分析 Prompt 版本")).toHaveValue(
        promptVersionId,
      );
      expect(screen.getByRole("option", { name: "V1" })).toBeInTheDocument();
      expect(screen.queryByRole("option", { name: "V2" })).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "开始分析当前版本" }),
      ).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("button", { name: "开始分析当前版本" }));
    expect(
      await screen.findByRole("heading", { name: "分析修订 1" }),
    ).toBeInTheDocument();

    const createAnalysisCall = fetchMock.mock.calls.find(
      (call) =>
        call[1]?.method === "POST" &&
        String(call[0]).endsWith("/analysis-tasks"),
    );
    expect(createAnalysisCall).toBeDefined();
    expect(
      new Headers(createAnalysisCall?.[1]?.headers).get("Idempotency-Key"),
    ).toBe("01010101-0101-4101-8101-010101010101");
    expect(JSON.parse(String(createAnalysisCall?.[1]?.body))).toEqual({
      model_config_id: modelId,
      prompt_version_id: promptVersionId,
      analysis_contract_version: "requirement-analysis-1.0",
      analysis_schema_version: "1.0",
    });
  });

  it("renders V2 clarification question metadata and evidence", async () => {
    const analysisId = "analysis-00000000-0000-4000-8000-000000000002";
    const analysis = {
      id: analysisId,
      document_version_id: version.id,
      revision_no: 2,
      is_current: true,
      status: "succeeded",
      analysis_schema_version: "2.0",
      analysis_result: {
        module: "登录系统",
        summary: "支持邮箱登录。",
      },
      analysis_sha256: "d".repeat(64),
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-09T00:00:00Z",
      finished_at: "2026-12-09T00:01:00Z",
    };
    const question = {
      id: "question-00000000-0000-4000-8000-000000000001",
      analysis_id: analysisId,
      question_no: 1,
      question_id: "Q001",
      question_key: "Q001",
      question_text: "登录失败后是否允许立即重试？",
      source_text: "用户可以使用邮箱登录。",
      question_type: "missing_information",
      related_rule_ids: ["R001"],
      impact: "high",
      suggested_resolution: "明确重试限制和锁定策略。",
      current_status: "pending",
      latest_event: null,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes(`/organizations/${organizationId}/projects?`)) {
        return response([project]);
      }
      if (url.endsWith(`/projects/${projectId}/requirement-documents`)) {
        return response([document]);
      }
      if (
        url.endsWith(
          `/projects/${projectId}/requirement-documents/${documentId}/versions`,
        )
      ) {
        return response([version]);
      }
      if (url.endsWith(`/organizations/${organizationId}/ai/providers`)) {
        return response([]);
      }
      if (url.endsWith(`/organizations/${organizationId}/ai/models`)) {
        return response([]);
      }
      if (url.endsWith(`/organizations/${organizationId}/prompts`)) {
        return response([]);
      }
      if (
        url.endsWith(
          `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
        )
      ) {
        return response([analysis]);
      }
      if (
        url.endsWith(`/projects/${projectId}/analyses/${analysisId}/questions`)
      ) {
        return response([question]);
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    renderPage();
    await screen.findByText("用户可以使用邮箱登录。");
    fireEvent.click(screen.getByRole("button", { name: "打开分析工作区" }));

    expect(
      await screen.findByRole("heading", {
        name: /登录失败后是否允许立即重试？/,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText(/类型：missing_information/)).toBeInTheDocument();
    expect(screen.getByText(/影响：high/)).toBeInTheDocument();
    expect(screen.getByText("关联规则：R001")).toBeInTheDocument();
    expect(
      screen.getByText("原文依据：用户可以使用邮箱登录。"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("建议确认方向：明确重试限制和锁定策略。"),
    ).toBeInTheDocument();
  });

  it("appends clarification events, preserves history, and advances the optimistic revision", async () => {
    const analysisId = "analysis-00000000-0000-4000-8000-000000000003";
    const questionId = "question-00000000-0000-4000-8000-000000000003";
    const analysis = {
      id: analysisId,
      document_version_id: version.id,
      revision_no: 1,
      is_current: true,
      status: "succeeded",
      analysis_schema_version: "2.0",
      analysis_result: { summary: "需要确认重试策略。" },
      analysis_sha256: "e".repeat(64),
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-09T00:00:00Z",
      finished_at: "2026-12-09T00:01:00Z",
    };
    const question = {
      id: questionId,
      analysis_id: analysisId,
      question_no: 1,
      question_id: "Q003",
      question_key: "Q003",
      question_text: "登录失败后是否允许立即重试？",
      source_text: "用户可以使用邮箱登录。",
      question_type: "missing_information",
      related_rule_ids: ["R003"],
      impact: "high",
      suggested_resolution: "明确重试限制。",
      current_status: "pending" as "pending" | "confirmed",
      clarification_revision: 0,
      latest_event: null as null | Record<string, unknown>,
    };
    const secondQuestionId = "question-00000000-0000-4000-8000-000000000013";
    const secondQuestion = {
      ...question,
      id: secondQuestionId,
      question_no: 2,
      question_id: "Q013",
      question_key: "Q013",
      question_text: "密码登录连续失败后是否应独立锁定？",
      source_text: "密码登录失败达到阈值后应锁定。",
      clarification_revision: 0,
      latest_event: null as null | Record<string, unknown>,
    };
    const questionEvents = new Map<string, Array<Record<string, unknown>>>([
      [questionId, []],
      [secondQuestionId, []],
    ]);
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.includes(`/organizations/${organizationId}/projects?`)) {
          return response([project]);
        }
        if (url.endsWith(`/projects/${projectId}/requirement-documents`)) {
          return response([document]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/versions`,
          )
        ) {
          return response([version]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/providers`)) {
          return response([]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/models`)) {
          return response([]);
        }
        if (url.endsWith(`/organizations/${organizationId}/prompts`)) {
          return response([]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
          )
        ) {
          return response([analysis]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/analyses/${analysisId}/questions`,
          )
        ) {
          return response([question, secondQuestion]);
        }
        const eventHistoryQuestionId = url.endsWith("/events")
          ? url.split("/questions/")[1]?.split("/")[0]
          : undefined;
        if (eventHistoryQuestionId) {
          return response(questionEvents.get(eventHistoryQuestionId) ?? []);
        }
        const eventWriteQuestionId = url.endsWith("/resolution-events")
          ? url.split("/questions/")[1]?.split("/")[0]
          : undefined;
        if (eventWriteQuestionId && init?.method === "POST") {
          const activeQuestion = [question, secondQuestion].find(
            (item) => item.id === eventWriteQuestionId,
          );
          if (!activeQuestion) throw new Error("Unknown question event target");
          const body = JSON.parse(String(init.body)) as {
            action: "resolved" | "revised" | "reopened";
            resolution_text: string | null;
            comment: string | null;
            expected_clarification_revision: number;
          };
          expect(body.expected_clarification_revision).toBe(
            activeQuestion.clarification_revision,
          );
          const event = {
            id: `event-${questionEvents.get(activeQuestion.id)!.length + 1}`,
            question_id: activeQuestion.id,
            analysis_id: analysisId,
            revision_no: activeQuestion.clarification_revision + 1,
            action: body.action,
            resolution_text: body.resolution_text,
            comment: body.comment,
            actor_user_id: "user-1",
            created_at: `2026-12-09T00:0${questionEvents.get(activeQuestion.id)!.length + 2}:00Z`,
          };
          questionEvents.get(activeQuestion.id)!.push(event);
          activeQuestion.clarification_revision += 1;
          activeQuestion.current_status =
            body.action === "reopened" ? "pending" : "confirmed";
          activeQuestion.latest_event = event;
          return response(event, 201);
        }
        throw new Error(`Unexpected request: ${url}`);
      });

    renderPage();
    await screen.findByText("用户可以使用邮箱登录。");
    fireEvent.click(screen.getByRole("button", { name: "打开分析工作区" }));
    expect(
      await screen.findByRole("heading", { name: "分析修订 1" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getAllByRole("button", { name: "查看澄清记录与操作" })[0]!,
    );

    fireEvent.change(screen.getByLabelText("确认结论"), {
      target: { value: "连续失败 5 次后锁定 10 分钟。" },
    });
    fireEvent.change(screen.getByLabelText("操作备注（选填）"), {
      target: { value: "产品负责人确认。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "确认问题" }));
    expect(await screen.findByText(/修订 #1/)).toBeInTheDocument();
    expect(await screen.findByText(/已确认/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("修订后的确认结论"), {
      target: { value: "连续失败 3 次后锁定 15 分钟。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "修订确认结论" }));
    expect(await screen.findByText(/修订 #2/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "重新打开问题" }));
    expect(await screen.findByText(/修订 #3/)).toBeInTheDocument();
    expect(screen.getAllByText(/待澄清/)).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "查看澄清记录与操作" }));
    fireEvent.change(screen.getByLabelText("确认结论"), {
      target: { value: "连续失败 5 次后独立锁定 10 分钟。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "确认问题" }));
    expect(await screen.findByText(/修订 #1/)).toBeInTheDocument();
    expect(question.clarification_revision).toBe(3);
    expect(secondQuestion.clarification_revision).toBe(1);

    const writes = fetchMock.mock.calls.filter(
      (call) =>
        call[1]?.method === "POST" &&
        String(call[0]).endsWith("/resolution-events"),
    );
    expect(writes).toHaveLength(4);
    expect(writes.map((call) => JSON.parse(String(call[1]?.body)))).toEqual([
      {
        action: "resolved",
        resolution_text: "连续失败 5 次后锁定 10 分钟。",
        comment: "产品负责人确认。",
        expected_clarification_revision: 0,
      },
      {
        action: "revised",
        resolution_text: "连续失败 3 次后锁定 15 分钟。",
        comment: null,
        expected_clarification_revision: 1,
      },
      {
        action: "reopened",
        resolution_text: null,
        comment: null,
        expected_clarification_revision: 2,
      },
      {
        action: "resolved",
        resolution_text: "连续失败 5 次后独立锁定 10 分钟。",
        comment: null,
        expected_clarification_revision: 0,
      },
    ]);
  });

  it("refreshes clarification state and event history after a revision conflict", async () => {
    const analysisId = "analysis-00000000-0000-4000-8000-000000000004";
    const questionId = "question-00000000-0000-4000-8000-000000000004";
    const analysis = {
      id: analysisId,
      document_version_id: version.id,
      revision_no: 1,
      is_current: true,
      status: "succeeded",
      analysis_schema_version: "2.0",
      analysis_result: { summary: "需要确认会话过期策略。" },
      analysis_sha256: "f".repeat(64),
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-09T00:00:00Z",
      finished_at: "2026-12-09T00:01:00Z",
    };
    const question = {
      id: questionId,
      analysis_id: analysisId,
      question_no: 1,
      question_id: "Q004",
      question_key: "Q004",
      question_text: "会话过期后是否自动跳转登录页？",
      source_text: "用户可以使用邮箱登录。",
      question_type: "ambiguity",
      related_rule_ids: ["R004"],
      impact: "medium",
      suggested_resolution: "明确过期后的页面行为。",
      current_status: "pending" as "pending" | "confirmed",
      clarification_revision: 0,
      latest_event: null as null | Record<string, unknown>,
    };
    const events: Array<Record<string, unknown>> = [];
    const externalEvent = {
      id: "external-event-1",
      question_id: questionId,
      analysis_id: analysisId,
      revision_no: 1,
      action: "resolved",
      resolution_text: "会话过期后跳转登录页。",
      comment: "另一位成员已先行确认。",
      actor_user_id: "user-2",
      created_at: "2026-12-09T00:03:00Z",
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.includes(`/organizations/${organizationId}/projects?`)) {
          return response([project]);
        }
        if (url.endsWith(`/projects/${projectId}/requirement-documents`)) {
          return response([document]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/versions`,
          )
        ) {
          return response([version]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/providers`)) {
          return response([]);
        }
        if (url.endsWith(`/organizations/${organizationId}/ai/models`)) {
          return response([]);
        }
        if (url.endsWith(`/organizations/${organizationId}/prompts`)) {
          return response([]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
          )
        ) {
          return response([analysis]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/analyses/${analysisId}/questions`,
          )
        ) {
          return response([question]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/analyses/${analysisId}/questions/${questionId}/events`,
          )
        ) {
          return response(events);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/analyses/${analysisId}/questions/${questionId}/resolution-events`,
          ) &&
          init?.method === "POST"
        ) {
          question.clarification_revision = 1;
          question.current_status = "confirmed";
          question.latest_event = externalEvent;
          events.push(externalEvent);
          return response(
            {
              detail: {
                code: "CLARIFICATION_REVISION_CONFLICT",
                message: "Clarification revision changed; refresh and retry",
              },
            },
            409,
          );
        }
        throw new Error(`Unexpected request: ${url}`);
      });

    renderPage();
    await screen.findByText("用户可以使用邮箱登录。");
    fireEvent.click(screen.getByRole("button", { name: "打开分析工作区" }));
    await screen.findByRole("heading", { name: "分析修订 1" });
    fireEvent.click(
      await screen.findByRole("button", { name: "查看澄清记录与操作" }),
    );
    fireEvent.change(screen.getByLabelText("确认结论"), {
      target: { value: "会话过期后停留在原页面。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "确认问题" }));

    expect(
      await screen.findByText(
        "问题状态或澄清修订号已被其他操作更新。已刷新最新状态，请核对事件历史后重新提交。",
      ),
    ).toBeInTheDocument();
    expect(await screen.findByText(/修订 #1/)).toBeInTheDocument();
    expect(await screen.findByText(/会话过期后跳转登录页/)).toBeInTheDocument();
    expect(screen.getByText(/已确认/)).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(
        (call) =>
          call[1]?.method === "POST" &&
          String(call[0]).endsWith("/resolution-events"),
      ),
    ).toHaveLength(1);
  });

  it("uploads a requirement file and selects the newly created immutable version", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response([project]))
      .mockResolvedValueOnce(response([document]))
      .mockResolvedValueOnce(response([version]))
      .mockResolvedValueOnce(response(latestVersion, 201))
      .mockResolvedValueOnce(response([latestVersion, version]));

    renderPage();
    await screen.findByText("用户可以使用邮箱登录。");

    const file = new File(
      ["# Login requirements\\nUsers can sign in."],
      "login-requirements.md",
      { type: "text/markdown" },
    );
    const fileInput = screen.getByLabelText("选择文件") as HTMLInputElement;
    fireEvent.change(fileInput, {
      target: { files: [file] },
    });
    expect(screen.getByLabelText("选择文件")).toBe(fileInput);
    expect(fileInput.files?.[0]).toBe(file);
    expect(
      screen.getByText("已选择文件：login-requirements.md"),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("需求正文"), {
      target: { value: "本次通过文件上传创建版本。" },
    });
    fireEvent.submit(screen.getByRole("form", { name: "上传需求文件" }));

    await screen.findByText("新版正文：支持邮箱与密码登录。");
    expect(screen.getByRole("button", { name: /版本 2/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    const uploadCall = fetchMock.mock.calls.find(
      (call) =>
        call[1]?.method === "POST" &&
        String(call[0]).endsWith(
          `/projects/${projectId}/requirement-documents/${documentId}/versions`,
        ),
    );
    expect(uploadCall).toBeDefined();
    expect(uploadCall?.[1]?.body).toBeInstanceOf(FormData);
    expect((uploadCall?.[1]?.body as FormData).get("file")).toBe(file);
    expect(new Headers(uploadCall?.[1]?.headers).has("Content-Type")).toBe(
      false,
    );
  });
});
