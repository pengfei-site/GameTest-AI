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

function renderPage(initialEntry = "/requirements") {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>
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
      screen.getByRole("complementary", { name: "需求文档列表" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "需求文档：登录需求" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("搜索需求文档")).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "需求文档详情" }),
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
      analysis_schema_version: "2.0",
      analysis_result: null,
      analysis_sha256: null,
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-09T00:00:00Z",
      finished_at: null,
    };
    let analyses: (typeof analysis)[] = [];

    vi.stubGlobal("crypto", {
      randomUUID: () => "analysis-idempotency-key",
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
              id: promptVersionId,
              prompt_template_id: promptId,
              version_no: 1,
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
    ).toBe("analysis-idempotency-key");
    expect(JSON.parse(String(createAnalysisCall?.[1]?.body))).toEqual({
      model_config_id: modelId,
      prompt_version_id: promptVersionId,
      analysis_schema_version: "2.0",
    });
  });

  it("opens the requested analysis, document and immutable version from a task result link", async () => {
    /** 验证任务结果深链可直接定位项目、需求文档、版本和分析工作区。 */
    const analysis = {
      id: "analysis-1",
      document_version_id: version.id,
      revision_no: 1,
      is_current: true,
      status: "succeeded",
      analysis_schema_version: "2.0",
      analysis_result: {
        summary: "账号登录规则分析",
        business_rules: [
          {
            rule_id: "BR-001",
            rule_text: "用户可以使用邮箱登录。",
            source_text: "支持邮箱登录。",
            status: "confirmed",
          },
        ],
      },
      modules: [
        {
          module_id: "module-auth",
          module_key: "AUTH",
          module_name: "账号登录",
          is_other: false,
        },
        {
          module_id: "module-other",
          module_key: "OTHER",
          module_name: "其他模块",
          is_other: true,
        },
      ],
      analysis_sha256: "d".repeat(64),
      source_content_sha256: version.content_sha256,
      clarification_revision: 0,
      created_at: "2026-12-01T00:00:00Z",
      finished_at: "2026-12-01T00:00:01Z",
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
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
          url.endsWith(`/projects/${projectId}/analyses/analysis-1/questions`)
        ) {
          return response([]);
        }
        if (
          url.endsWith(
            `/projects/${projectId}/analyses/analysis-1/generation-readiness`,
          )
        ) {
          return response({
            analysis_id: "analysis-1",
            can_generate_test_points: true,
            blockers: [],
            clarification_revision: 0,
          });
        }
        throw new Error(`Unexpected request: ${url}`);
      });

    renderPage(
      `/requirements?projectId=${projectId}&documentId=${documentId}&versionId=${version.id}&analysisId=analysis-1`,
    );

    expect(
      await screen.findByText("用户可以使用邮箱登录。"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("需求所属项目")).toHaveValue(projectId);
    expect(
      screen.getByRole("button", { name: "需求文档：登录需求" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText("账号登录规则分析")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "功能模块" }),
    ).toBeInTheDocument();
    expect(screen.getByText("账号登录")).toBeInTheDocument();
    expect(screen.getByText("所属模块：账号登录")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "收起分析工作区" }),
    ).toHaveAttribute("aria-expanded", "true");
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((call) =>
          String(call[0]).endsWith(
            `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
          ),
        ),
      ).toBe(true);
    });
  });

  it("filters the document list and changes the selected document without losing list context", async () => {
    const secondDocument = {
      ...document,
      id: "document-00000000-0000-4000-8000-000000000002",
      title: "支付需求",
      description: "支付流程与退款规则",
    };
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(response([project]))
      .mockResolvedValueOnce(response([document, secondDocument]))
      .mockResolvedValueOnce(response([version]))
      .mockResolvedValueOnce(response([latestVersion]));

    renderPage();

    const firstItem = await screen.findByRole("button", {
      name: "需求文档：登录需求",
    });
    const secondItem = screen.getByRole("button", {
      name: "需求文档：支付需求",
    });
    expect(firstItem).toHaveAttribute("aria-pressed", "true");

    fireEvent.change(screen.getByLabelText("搜索需求文档"), {
      target: { value: "支付" },
    });
    expect(firstItem).not.toBeInTheDocument();
    expect(secondItem).toBeInTheDocument();

    fireEvent.click(secondItem);
    expect(secondItem).toHaveAttribute("aria-pressed", "true");
    expect(
      await screen.findByText("新版正文：支持邮箱与密码登录。"),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("搜索需求文档"), {
      target: { value: "" },
    });
    expect(
      screen.getByRole("button", { name: "需求文档：登录需求" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "需求文档：支付需求" }),
    ).toHaveAttribute("aria-pressed", "true");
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
