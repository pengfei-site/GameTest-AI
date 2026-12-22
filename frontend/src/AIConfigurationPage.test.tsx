import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { AIConfigurationPage } from "./AIConfigurationPage";
import { useAuthStore } from "./authStore";
import { getOrganizationPermissions } from "./identity";
import {
  getPromptVersion,
  createPromptTemplate,
  updatePromptTemplate,
  createPromptVersion,
  getAIConfigurationCapabilities,
  createAIProvider,
  createAIModel,
  updateAIModel,
  updateAIProvider,
  revokeAIProviderCredentials,
  listAIModels,
  listAIProviders,
  listConfigurationAudit,
  listPromptTemplates,
  listPromptVersionMetadata,
  listProviderCatalog,
} from "./aiConfigurationApi";

vi.mock("./identity", () => ({
  getOrganizationPermissions: vi.fn(),
}));
vi.mock("./aiConfigurationApi", () => ({
  getPromptVersion: vi.fn(),
  createPromptTemplate: vi.fn(),
  updatePromptTemplate: vi.fn(),
  createPromptVersion: vi.fn(),
  getAIConfigurationCapabilities: vi.fn(),
  createAIProvider: vi.fn(),
  createAIModel: vi.fn(),
  updateAIModel: vi.fn(),
  updateAIProvider: vi.fn(),
  revokeAIProviderCredentials: vi.fn(),
  listAIModels: vi.fn(),
  listAIProviders: vi.fn(),
  listConfigurationAudit: vi.fn(),
  listPromptTemplates: vi.fn(),
  listPromptVersionMetadata: vi.fn(),
  listProviderCatalog: vi.fn(),
}));

const permissionResponse = {
  data: {
    organization_id: "org-1",
    role_code: "owner",
    permission_codes: ["ai_config.read"],
  },
  meta: { request_id: "permissions" },
};
const providerResponse = {
  data: [
    {
      id: "provider-1",
      provider_catalog_id: "catalog-1",
      display_name: "Primary",
      base_url: "https://api.example.test/v1",
      status: "active",
      credential_configured: true,
      credential_revoked_at: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  meta: { request_id: "providers" },
};
const modelResponse = {
  data: [
    {
      id: "model-1",
      provider_config_id: "provider-1",
      model_code: "model-a",
      display_name: "Model A",
      parameters: {},
      capabilities: {},
      is_enabled: true,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  meta: { request_id: "models" },
};
const promptResponse = {
  data: [
    {
      id: "prompt-1",
      organization_id: "org-1",
      code: "test.prompt",
      name: "测试 Prompt",
      description: null,
      business_type: "testing",
      is_enabled: true,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  meta: { request_id: "prompts" },
};
const auditResponse = {
  data: [],
  next_cursor: null,
  meta: { request_id: "audit" },
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AIConfigurationPage />
    </QueryClientProvider>,
  );
}

afterEach(cleanup);
beforeEach(() => {
  useAuthStore.getState().setIdentity(
    {
      id: "user-1",
      email: "tester@example.com",
      display_name: "Tester",
    },
    [
      {
        id: "org-1",
        name: "Test organization",
        slug: "test-org",
        status: "active",
        created_at: "2026-01-01T00:00:00Z",
      },
    ],
  );
  useAuthStore.getState().selectOrganization("org-1");
  vi.mocked(getOrganizationPermissions)
    .mockReset()
    .mockResolvedValue(permissionResponse);
  vi.mocked(getAIConfigurationCapabilities)
    .mockReset()
    .mockResolvedValue({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: false,
        model: false,
        prompt: false,
      },
      meta: { request_id: "capabilities" },
    });
  vi.mocked(createAIProvider).mockReset();
  vi.mocked(createAIModel).mockReset();
  vi.mocked(updateAIModel).mockReset();
  vi.mocked(updateAIProvider).mockReset();
  vi.mocked(revokeAIProviderCredentials).mockReset();
  vi.mocked(listProviderCatalog)
    .mockReset()
    .mockResolvedValue({
      data: [
        {
          id: "catalog-1",
          code: "openai_compatible",
          display_name: "OpenAI Compatible",
          adapter_key: "openai_compatible",
          capabilities: {},
          is_enabled: true,
        },
      ],
      meta: { request_id: "catalog" },
    });
  vi.mocked(listAIProviders).mockReset().mockResolvedValue(providerResponse);
  vi.mocked(listAIModels).mockReset().mockResolvedValue(modelResponse);
  vi.mocked(listPromptTemplates).mockReset().mockResolvedValue(promptResponse);
  vi.mocked(listConfigurationAudit)
    .mockReset()
    .mockResolvedValue(auditResponse);
  vi.mocked(listPromptVersionMetadata)
    .mockReset()
    .mockResolvedValue({
      data: [],
      meta: { request_id: "versions" },
    });
  vi.mocked(getPromptVersion).mockReset();
  vi.mocked(createPromptTemplate).mockReset();
  vi.mocked(updatePromptTemplate).mockReset();
  vi.mocked(createPromptVersion).mockReset();
});

describe("AI configuration center", () => {
  it("shows read-only overview and counts", async () => {
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "AI 配置中心" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("已配置且未撤销")).toBeInTheDocument();
    expect(screen.getByText("只读模式")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /新建|保存|编辑|启用|禁用|撤销凭据/,
      }),
    ).not.toBeInTheDocument();
  });

  it("shows Provider management when capability is enabled", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockResolvedValueOnce({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: true,
        model: false,
        prompt: false,
      },
      meta: { request_id: "capabilities" },
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Provider" }));
    expect(
      await screen.findByRole("heading", { name: "新增 Provider" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "创建 Provider" }),
    ).toBeInTheDocument();
    expect(screen.getByText("配置管理能力已开放")).toBeInTheDocument();
  });

  it("fails closed when the effective capability query fails", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockRejectedValueOnce(
      new ApiError("Capability unavailable", 503, "service_unavailable"),
    );
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Provider" }));
    expect(
      screen.queryByRole("heading", { name: "新增 Provider" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "创建 Provider" }),
    ).not.toBeInTheDocument();
  });

  it("shows Model management only when its effective capability is enabled", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockResolvedValueOnce({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: false,
        model: true,
        prompt: false,
      },
      meta: { request_id: "capabilities" },
    });
    vi.mocked(createAIModel).mockResolvedValueOnce({
      data: modelResponse.data[0]!,
      meta: modelResponse.meta,
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    expect(
      await screen.findByRole("heading", { name: "新增 Model" }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("所属 Provider"), {
      target: { value: "provider-1" },
    });
    fireEvent.change(screen.getByLabelText("模型编码"), {
      target: { value: "new-model" },
    });
    fireEvent.change(screen.getByLabelText("显示名称"), {
      target: { value: "New Model" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建 Model" }));
    expect(createAIModel).toHaveBeenCalledWith("org-1", {
      provider_config_id: "provider-1",
      model_code: "new-model",
      display_name: "New Model",
      parameters: {},
      capabilities: {},
    });
  });

  it("edits and toggles a Model through the management API", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockResolvedValueOnce({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: false,
        model: true,
        prompt: false,
      },
      meta: { request_id: "capabilities" },
    });
    vi.mocked(updateAIModel).mockResolvedValue({
      data: modelResponse.data[0]!,
      meta: modelResponse.meta,
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    fireEvent.click(await screen.findByRole("button", { name: "编辑" }));
    const nameInputs = screen.getAllByLabelText("显示名称");
    fireEvent.change(nameInputs[nameInputs.length - 1]!, {
      target: { value: "Edited Model" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
    expect(updateAIModel).toHaveBeenCalledWith("org-1", "model-1", {
      display_name: "Edited Model",
      parameters: {},
      capabilities: {},
    });
    fireEvent.click(await screen.findByRole("button", { name: "停用" }));
    expect(updateAIModel).toHaveBeenLastCalledWith("org-1", "model-1", {
      is_enabled: false,
    });
  });

  it("keeps Model management read-only when the capability query fails", async () => {
    vi.mocked(getAIConfigurationCapabilities).mockRejectedValueOnce(
      new ApiError("Capability unavailable", 503, "service_unavailable"),
    );
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    expect(await screen.findByText(/Model 写入能力未开放/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "创建 Model" }),
    ).not.toBeInTheDocument();
  });

  it("shows provider and model data", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Provider" }));
    expect(
      await screen.findByText("https://api.example.test/v1"),
    ).toBeInTheDocument();
    expect(screen.getByText("OpenAI Compatible")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    expect(await screen.findByText("model-a")).toBeInTheDocument();
  });

  it.each([
    ["active", "已启用"],
    ["disabled", "已停用"],
    ["error", "异常"],
  ])("maps provider backend status %s to %s", async (status, label) => {
    vi.mocked(listAIProviders).mockResolvedValueOnce({
      ...providerResponse,
      data: providerResponse.data.map((item) => ({ ...item, status })),
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Provider" }));
    expect(await screen.findByText(label)).toBeInTheDocument();
  });

  it("fetches prompt body only after selecting a version", async () => {
    vi.mocked(listPromptVersionMetadata).mockResolvedValueOnce({
      data: [
        {
          id: "version-1",
          prompt_template_id: "prompt-1",
          version_no: 2,
          content_sha256: "abcdef0123456789",
          change_summary: "更新说明",
          created_by: "user-1",
          created_at: "2026-01-02T00:00:00Z",
        },
      ],
      meta: { request_id: "versions" },
    });
    vi.mocked(getPromptVersion).mockResolvedValueOnce({
      data: {
        id: "version-1",
        prompt_template_id: "prompt-1",
        version_no: 2,
        change_summary: "更新说明",
        created_by: "user-1",
        created_at: "2026-01-02T00:00:00Z",
        template_text: "只在详情读取的正文",
        variables_schema: {},
        output_schema: {},
      },
      meta: { request_id: "detail" },
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Prompt 模板" }));
    fireEvent.click(screen.getByRole("button", { name: /测试 Prompt/ }));
    fireEvent.click(await screen.findByRole("button", { name: /版本 2/ }));
    expect(await screen.findByText("只在详情读取的正文")).toBeInTheDocument();
    expect(listPromptVersionMetadata).toHaveBeenCalledWith("org-1", "prompt-1");
    expect(getPromptVersion).toHaveBeenCalledWith(
      "org-1",
      "prompt-1",
      "version-1",
    );
  });

  it("shows Prompt management when its capability is enabled", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockResolvedValueOnce({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: false,
        model: false,
        prompt: true,
      },
      meta: { request_id: "capabilities" },
    });
    vi.mocked(createPromptTemplate).mockResolvedValueOnce({
      data: {
        template: {
          ...promptResponse.data[0]!,
          id: "new-prompt",
          code: "new.prompt",
          name: "New Prompt",
        },
        initial_version: {
          id: "new-version",
          prompt_template_id: "new-prompt",
          version_no: 1,
          template_text: "new prompt body",
          variables_schema: {},
          output_schema: {},
          change_summary: "initial",
          created_by: "user-1",
          created_at: "2026-01-03T00:00:00Z",
        },
      },
      meta: { request_id: "create-prompt" },
    });
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Prompt 模板" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "新增 Prompt 模板" }),
    );
    fireEvent.change(screen.getByLabelText("模板编码"), {
      target: { value: "new.prompt" },
    });
    fireEvent.change(screen.getByLabelText("模板名称"), {
      target: { value: "New Prompt" },
    });
    fireEvent.change(screen.getByLabelText("Prompt 正文"), {
      target: { value: "new prompt body" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建模板及初始版本" }));
    expect(createPromptTemplate).toHaveBeenCalledWith("org-1", {
      code: "new.prompt",
      name: "New Prompt",
      description: null,
      business_type: "requirement_analysis",
      template_text: "new prompt body",
      variables_schema: {},
      output_schema: {},
      change_summary: null,
    });
  });

  it("keeps Prompt read-only when capability lookup fails", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: {
        ...permissionResponse.data,
        permission_codes: ["ai_config.read", "ai_config.manage"],
      },
    });
    vi.mocked(getAIConfigurationCapabilities).mockRejectedValueOnce(
      new ApiError("Capability unavailable", 503, "service_unavailable"),
    );
    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });
    fireEvent.click(screen.getByRole("button", { name: "Prompt 模板" }));
    expect(
      await screen.findByText(/Prompt 写入能力未开放/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "新增 Prompt 模板" }),
    ).not.toBeInTheDocument();
  });

  it("denies access without read permission", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...permissionResponse,
      data: { ...permissionResponse.data, permission_codes: [] },
    });
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "无权访问 AI 配置中心" }),
    ).toBeInTheDocument();
  });

  it.each([403, 404])("fails closed on permission error %s", async (status) => {
    vi.mocked(getOrganizationPermissions).mockRejectedValueOnce(
      new ApiError("Permission denied", status, "permission_denied"),
    );
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "无权访问 AI 配置中心" }),
    ).toBeInTheDocument();
  });

  // prettier-ignore
  it("switches AI configuration data between organizations", async () => {
    useAuthStore.getState().setIdentity(
      {
        id: "user-1",
        email: "tester@example.com",
        display_name: "Tester",
      },
      [
        {
          id: "org-1",
          name: "Organization One",
          slug: "org-one",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
        {
          id: "org-2",
          name: "Organization Two",
          slug: "org-two",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    );
    useAuthStore.getState().selectOrganization("org-1");

    type CapabilityResponse = Awaited<
      ReturnType<typeof getAIConfigurationCapabilities>
    >;
    let resolveOrganizationOneCapability!: (
      value: CapabilityResponse,
    ) => void;
    const organizationOneCapability = new Promise<CapabilityResponse>(
      (resolve) => {
        resolveOrganizationOneCapability = resolve;
      },
    );
    vi.mocked(getAIConfigurationCapabilities)
      .mockReset()
      .mockReturnValueOnce(organizationOneCapability)
      .mockResolvedValueOnce({
        data: {
          organization_id: "org-2",
          can_read: true,
          provider: false,
          model: false,
          prompt: false,
        },
        meta: { request_id: "org-2-capabilities" },
      });

    vi.mocked(listAIProviders)
      .mockReset()
      .mockResolvedValueOnce({
        data: [
          {
            id: "org-1-provider",
            provider_catalog_id: "catalog-1",
            display_name: "org-1 Provider",
            base_url: "https://api.example.test/v1",
            status: "active",
            credential_configured: true,
            credential_revoked_at: null,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ],
        meta: { request_id: "org-1-providers" },
      })
      .mockResolvedValueOnce({
        data: [
          {
            id: "org-2-provider",
            provider_catalog_id: "catalog-1",
            display_name: "org-2 Provider",
            base_url: "https://api.example.test/v1",
            status: "active",
            credential_configured: true,
            credential_revoked_at: null,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ],
        meta: { request_id: "org-2-providers" },
      });

    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Provider" }));
    expect(await screen.findByText("org-1 Provider")).toBeInTheDocument();

    useAuthStore.getState().selectOrganization("org-2");
    await vi.waitFor(() => {
      expect(
        vi.mocked(getAIConfigurationCapabilities),
      ).toHaveBeenCalledTimes(2);
    });
    fireEvent.click(await screen.findByRole("button", { name: "Provider" }));
    expect(await screen.findByText("org-2 Provider")).toBeInTheDocument();
    expect(screen.queryByText("org-1 Provider")).not.toBeInTheDocument();

    resolveOrganizationOneCapability({
      data: {
        organization_id: "org-1",
        can_read: true,
        provider: true,
        model: true,
        prompt: true,
      },
      meta: { request_id: "late-org-1-capabilities" },
    });
    expect(
      screen.queryByRole("button", { name: /新建 Provider|创建 Provider/ }),
    ).not.toBeInTheDocument();
  });

  it("clears editor, version detail, and audit cursor on organization switch", async () => {
    useAuthStore.getState().setIdentity(
      {
        id: "user-1",
        email: "tester@example.com",
        display_name: "Tester",
      },
      [
        {
          id: "org-1",
          name: "Organization One",
          slug: "org-one",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
        {
          id: "org-2",
          name: "Organization Two",
          slug: "org-two",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    );
    useAuthStore.getState().selectOrganization("org-1");

    vi.mocked(getAIConfigurationCapabilities)
      .mockReset()
      .mockResolvedValueOnce({
        data: {
          organization_id: "org-1",
          can_read: true,
          provider: true,
          model: false,
          prompt: true,
        },
        meta: { request_id: "org-1-capabilities" },
      })
      .mockResolvedValueOnce({
        data: {
          organization_id: "org-2",
          can_read: true,
          provider: false,
          model: false,
          prompt: false,
        },
        meta: { request_id: "org-2-capabilities" },
      });
    vi.mocked(listPromptVersionMetadata).mockResolvedValueOnce({
      data: [
        {
          id: "version-1",
          prompt_template_id: "prompt-1",
          version_no: 2,
          content_sha256: "abcdef0123456789",
          change_summary: "更新说明",
          created_by: "user-1",
          created_at: "2026-01-02T00:00:00Z",
        },
      ],
      meta: { request_id: "org-1-versions" },
    });
    vi.mocked(getPromptVersion).mockResolvedValueOnce({
      data: {
        id: "version-1",
        prompt_template_id: "prompt-1",
        version_no: 2,
        change_summary: "更新说明",
        created_by: "user-1",
        created_at: "2026-01-02T00:00:00Z",
        template_text: "org-1 private prompt body",
        variables_schema: {},
        output_schema: {},
      },
      meta: { request_id: "org-1-version-detail" },
    });
    vi.mocked(listConfigurationAudit)
      .mockReset()
      .mockResolvedValueOnce({
        data: [],
        next_cursor: "org-1-audit-cursor",
        meta: { request_id: "org-1-audit-first-page" },
      })
      .mockResolvedValue(auditResponse);

    renderPage();
    await screen.findByRole("heading", { name: "AI 配置中心" });

    fireEvent.click(screen.getByRole("button", { name: "Provider" }));
    fireEvent.click(await screen.findByRole("button", { name: "编辑" }));
    fireEvent.change(screen.getByLabelText("显示名称"), {
      target: { value: "Unsaved Organization One Name" },
    });
    expect(screen.getByLabelText("显示名称")).toHaveValue(
      "Unsaved Organization One Name",
    );

    fireEvent.click(screen.getByRole("button", { name: "Prompt 模板" }));
    fireEvent.click(screen.getByRole("button", { name: /测试 Prompt/ }));
    fireEvent.click(await screen.findByRole("button", { name: /版本 2/ }));
    expect(
      await screen.findByText("org-1 private prompt body"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "配置审计" }));
    expect(await screen.findByText(/第 1 页/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    expect(await screen.findByText(/第 2 页/)).toBeInTheDocument();
    expect(listConfigurationAudit).toHaveBeenCalledWith(
      "org-1",
      expect.objectContaining({ cursor: "org-1-audit-cursor" }),
    );

    useAuthStore.getState().selectOrganization("org-2");
    await vi.waitFor(() => {
      expect(getAIConfigurationCapabilities).toHaveBeenCalledTimes(2);
    });

    fireEvent.click(await screen.findByRole("button", { name: "Provider" }));
    expect(await screen.findByText("Primary")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "编辑 Provider" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Prompt 模板" }));
    expect(
      screen.queryByText("org-1 private prompt body"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "配置审计" }));
    expect(await screen.findByText(/第 1 页/)).toBeInTheDocument();
    await vi.waitFor(() => {
      expect(listConfigurationAudit).toHaveBeenCalledWith(
        "org-2",
        expect.objectContaining({ cursor: undefined }),
      );
    });
  });
});
