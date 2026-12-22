import type { FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError } from "./api";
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
  type AuditEvent,
  type AIModel,
  type PromptTemplate,
  type PromptCreatePayload,
  type AIProvider,
  type ProviderCatalog,
} from "./aiConfigurationApi";
import { useAuthStore } from "./authStore";
import { getOrganizationPermissions } from "./identity";

type Tab = "overview" | "providers" | "models" | "prompts" | "audit";

const tabs: { id: Tab; label: string }[] = [
  { id: "overview", label: "配置概览" },
  { id: "providers", label: "Provider" },
  { id: "models", label: "Model" },
  { id: "prompts", label: "Prompt 模板" },
  { id: "audit", label: "配置审计" },
];

function dateLabel(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function StateMessage({ children }: { children: string }) {
  return <div className="ai-config-state">{children}</div>;
}

function LoadingState() {
  return <StateMessage>正在加载配置数据…</StateMessage>;
}

function providerStatusLabel(status: string): string {
  switch (status) {
    case "active":
      return "已启用";
    case "disabled":
      return "已停用";
    case "error":
      return "异常";
    default:
      return "未知";
  }
}

function ErrorState({ error, retry }: { error: unknown; retry: () => void }) {
  const denied = error instanceof ApiError && [403, 404].includes(error.status);
  return (
    <div className="ai-config-state error-state" role="alert">
      <strong>{denied ? "当前组织无权读取此数据" : "数据加载失败"}</strong>
      <p>
        {denied
          ? "请确认当前组织成员身份及 ai_config.read 权限。"
          : error instanceof Error
            ? error.message
            : "请求失败，请稍后重试。"}
      </p>
      <button type="button" className="secondary-button" onClick={retry}>
        重试
      </button>
    </div>
  );
}

function AuditTable({ events }: { events: AuditEvent[] }) {
  if (!events.length) {
    return <StateMessage>当前筛选条件下没有审计记录。</StateMessage>;
  }
  return (
    <div className="ai-config-table-wrap">
      <table className="ai-config-table">
        <thead>
          <tr>
            <th>时间</th>
            <th>操作者</th>
            <th>操作</th>
            <th>资源</th>
            <th>变更字段</th>
            <th>结果</th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr key={event.id}>
              <td>{dateLabel(event.created_at)}</td>
              <td>
                <code>{event.actor_user_id}</code>
              </td>
              <td>
                <code>{event.action}</code>
              </td>
              <td>
                {event.resource_type}
                <small>{event.resource_id}</small>
              </td>
              <td>{event.changed_fields.join("、") || "—"}</td>
              <td>{event.result === "success" ? "成功" : event.result}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PromptPanel({
  organizationId,
  prompts,
  canManage,
  onRefresh,
}: {
  organizationId: string;
  prompts: PromptTemplate[];
  canManage: boolean;
  onRefresh: () => Promise<unknown>;
}) {
  const [templateId, setTemplateId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(false);
  const [appending, setAppending] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [businessType, setBusinessType] = useState<
    PromptCreatePayload["business_type"]
  >("requirement_analysis");
  const [templateText, setTemplateText] = useState("");
  const [variablesText, setVariablesText] = useState("{}");
  const [outputText, setOutputText] = useState("{}");
  const [changeSummary, setChangeSummary] = useState("");
  const versions = useQuery({
    queryKey: ["ai-config-prompt-versions", organizationId, templateId],
    queryFn: () => listPromptVersionMetadata(organizationId, templateId),
    enabled: Boolean(templateId),
  });
  const detail = useQuery({
    queryKey: [
      "ai-config-prompt-version",
      organizationId,
      templateId,
      versionId,
    ],
    queryFn: () => getPromptVersion(organizationId, templateId, versionId),
    enabled: Boolean(templateId && versionId),
  });
  const selected = prompts.find((item) => item.id === templateId);
  const organizationTemplate = Boolean(selected?.organization_id);

  const resetVersionForm = () => {
    setTemplateText("");
    setVariablesText("{}");
    setOutputText("{}");
    setChangeSummary("");
  };

  const parseObject = (
    value: string,
    label: string,
  ): Record<string, unknown> => {
    const parsed: unknown = JSON.parse(value);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error(label + "必须是 JSON 对象");
    }
    return parsed as Record<string, unknown>;
  };

  async function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const result = await createPromptTemplate(organizationId, {
        code: code.trim(),
        name: name.trim(),
        description: description.trim() || null,
        business_type: businessType,
        template_text: templateText,
        variables_schema: parseObject(variablesText, "变量 Schema"),
        output_schema: parseObject(outputText, "输出 Schema"),
        change_summary: changeSummary.trim() || null,
      });
      setCreating(false);
      setTemplateId(result.data.template.id);
      setVersionId(result.data.initial_version.id);
      setCode("");
      setName("");
      setDescription("");
      resetVersionForm();
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Prompt 创建失败");
    } finally {
      setSaving(false);
    }
  }

  function beginEdit() {
    if (!selected || !selected.organization_id) return;
    setName(selected.name);
    setDescription(selected.description ?? "");
    setEditing(true);
    setError("");
  }

  async function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !organizationTemplate) return;
    setSaving(true);
    setError("");
    try {
      await updatePromptTemplate(organizationId, selected.id, {
        name: name.trim(),
        description: description.trim() || null,
      });
      setEditing(false);
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Prompt 模板更新失败");
    } finally {
      setSaving(false);
    }
  }

  async function toggleTemplate() {
    if (!selected || !organizationTemplate) return;
    const nextEnabled = !selected.is_enabled;
    const confirmation = nextEnabled
      ? "确定启用此 Prompt 模板吗？"
      : "确定停用此 Prompt 模板吗？";
    if (!window.confirm(confirmation)) return;
    setSaving(true);
    setError("");
    try {
      await updatePromptTemplate(organizationId, selected.id, {
        is_enabled: nextEnabled,
      });
      await onRefresh();
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Prompt 模板状态更新失败",
      );
    } finally {
      setSaving(false);
    }
  }

  async function submitVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !organizationTemplate) return;
    setSaving(true);
    setError("");
    try {
      const result = await createPromptVersion(organizationId, selected.id, {
        template_text: templateText,
        variables_schema: parseObject(variablesText, "变量 Schema"),
        output_schema: parseObject(outputText, "输出 Schema"),
        change_summary: changeSummary.trim() || null,
      });
      setVersionId(result.data.id);
      setAppending(false);
      resetVersionForm();
      await versions.refetch();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Prompt 版本追加失败");
    } finally {
      setSaving(false);
    }
  }

  const versionForm = (
    <>
      <label>
        Prompt 正文
        <textarea
          required
          rows={8}
          value={templateText}
          onChange={(event) => setTemplateText(event.target.value)}
        />
      </label>
      <label>
        Variables Schema（JSON 对象）
        <textarea
          rows={4}
          value={variablesText}
          onChange={(event) => setVariablesText(event.target.value)}
        />
      </label>
      <label>
        Output Schema（JSON 对象）
        <textarea
          rows={4}
          value={outputText}
          onChange={(event) => setOutputText(event.target.value)}
        />
      </label>
      <label>
        变更说明
        <input
          maxLength={500}
          value={changeSummary}
          onChange={(event) => setChangeSummary(event.target.value)}
        />
      </label>
    </>
  );

  return (
    <div className="ai-config-prompt-management">
      {error ? (
        <div className="ai-config-state error-state" role="alert">
          {error}
        </div>
      ) : null}
      {canManage ? (
        <div className="ai-config-section-heading">
          <span>
            组织模板可管理；系统模板保持只读。版本仅允许追加，不可覆盖或删除。
          </span>
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              setCreating((value) => !value);
              setError("");
            }}
          >
            {creating ? "取消创建" : "新增 Prompt 模板"}
          </button>
        </div>
      ) : (
        <p className="ai-config-readonly-note">
          Prompt 写入能力未开放或能力查询不可用，当前为只读模式。
        </p>
      )}
      {creating && canManage ? (
        <form
          className="dashboard-section ai-config-form"
          onSubmit={submitCreate}
        >
          <h3>创建组织 Prompt 模板</h3>
          <label>
            模板编码
            <input
              required
              maxLength={100}
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
          </label>
          <label>
            模板名称
            <input
              required
              maxLength={160}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <label>
            描述
            <input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </label>
          <label>
            业务类型
            <select
              value={businessType}
              onChange={(event) =>
                setBusinessType(
                  event.target.value as PromptCreatePayload["business_type"],
                )
              }
            >
              <option value="requirement_analysis">需求分析</option>
              <option value="test_point_generation">测试点生成</option>
              <option value="test_case_generation">测试用例生成</option>
              <option value="validation">校验</option>
            </select>
          </label>
          {versionForm}
          <button
            type="submit"
            className="primary-button"
            disabled={
              saving ||
              !code.trim() ||
              !name.trim() ||
              !templateText.trim()
            }
          >
            {saving ? "创建中…" : "创建模板及初始版本"}
          </button>
        </form>
      ) : null}
      <div className="ai-config-panel-grid">
        <section className="dashboard-section">
          <div className="ai-config-section-heading">
            <h2>Prompt 模板</h2>
            <span>{prompts.length} 个</span>
          </div>
          {!prompts.length ? (
            <StateMessage>当前组织暂无 Prompt 模板。</StateMessage>
          ) : (
            <div className="ai-config-list">
              {prompts.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={
                    "ai-config-list-item" +
                    (templateId === item.id ? " selected" : "")
                  }
                  onClick={() => {
                    setTemplateId(item.id);
                    setVersionId("");
                    setEditing(false);
                    setAppending(false);
                    setError("");
                  }}
                >
                  <strong>{item.name}</strong>
                  <span>
                    {item.code} · {item.business_type}
                  </span>
                  <small>
                    {item.organization_id ? "组织模板" : "系统模板"} ·{" "}
                    {item.is_enabled ? "已启用" : "已停用"}
                  </small>
                  {item.description ? <small>{item.description}</small> : null}
                </button>
              ))}
            </div>
          )}
        </section>
        <section className="dashboard-section">
          <div className="ai-config-section-heading">
            <h2>版本记录</h2>
            <span>{selected?.name ?? "选择模板"}</span>
          </div>
          {selected && canManage && organizationTemplate ? (
            <div className="ai-config-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={saving}
                onClick={beginEdit}
              >
                编辑模板信息
              </button>
              <button
                type="button"
                className="secondary-button"
                disabled={saving}
                onClick={() => void toggleTemplate()}
              >
                {selected.is_enabled ? "停用模板" : "启用模板"}
              </button>
              <button
                type="button"
                className="secondary-button"
                disabled={saving}
                onClick={() => {
                  setAppending((value) => !value);
                  resetVersionForm();
                  setError("");
                }}
              >
                {appending ? "取消追加" : "追加新版本"}
              </button>
            </div>
          ) : null}
          {editing && selected && canManage && organizationTemplate ? (
            <form className="ai-config-form" onSubmit={submitEdit}>
              <h3>编辑模板信息</h3>
              <label>
                模板名称
                <input
                  required
                  maxLength={160}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </label>
              <label>
                描述
                <input
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                />
              </label>
              <button
                type="submit"
                className="primary-button"
                disabled={saving || !name.trim()}
              >
                {saving ? "保存中…" : "保存模板信息"}
              </button>
            </form>
          ) : null}
          {appending && selected && canManage && organizationTemplate ? (
            <form className="ai-config-form" onSubmit={submitVersion}>
              <h3>追加 Prompt 版本</h3>
              {versionForm}
              <button
                type="submit"
                className="primary-button"
                disabled={saving || !templateText.trim()}
              >
                {saving ? "提交中…" : "追加不可变版本"}
              </button>
            </form>
          ) : null}
          {!templateId ? (
            <StateMessage>选择一个模板查看版本记录。</StateMessage>
          ) : versions.isPending ? (
            <LoadingState />
          ) : versions.isError ? (
            <ErrorState
              error={versions.error}
              retry={() => void versions.refetch()}
            />
          ) : !versions.data?.data.length ? (
            <StateMessage>该模板尚无版本。</StateMessage>
          ) : (
            <div className="ai-config-list">
              {versions.data.data.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={
                    "ai-config-list-item" +
                    (versionId === item.id ? " selected" : "")
                  }
                  onClick={() => setVersionId(item.id)}
                >
                  <strong>版本 {item.version_no}</strong>
                  <span>{item.change_summary || "未填写变更说明"}</span>
                  <small>
                    SHA-256：{item.content_sha256.slice(0, 12)}… ·{" "}
                    {dateLabel(item.created_at)}
                  </small>
                </button>
              ))}
            </div>
          )}
          {versionId ? (
            <div className="ai-config-version-detail">
              {detail.isPending ? (
                <LoadingState />
              ) : detail.isError ? (
                <ErrorState
                  error={detail.error}
                  retry={() => void detail.refetch()}
                />
              ) : detail.data ? (
                <>
                  <div className="ai-config-section-heading">
                    <h3>版本正文（只读）</h3>
                    <span>不可变版本</span>
                  </div>
                  <pre>{detail.data.data.template_text}</pre>
                </>
              ) : null}
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}

function ProviderManagementPanel({
  organizationId,
  providers,
  catalog,
  canManage,
  onRefresh,
}: {
  organizationId: string;
  providers: AIProvider[];
  catalog: ProviderCatalog[];
  canManage: boolean;
  onRefresh: () => Promise<unknown>;
}) {
  const [displayName, setDisplayName] = useState("");
  const [catalogId, setCatalogId] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editName, setEditName] = useState("");
  const [editBaseUrl, setEditBaseUrl] = useState("");
  const [editStatus, setEditStatus] = useState<string>("active");
  const [replacementKey, setReplacementKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function createProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      await createAIProvider(organizationId, {
        provider_catalog_id: catalogId,
        display_name: displayName.trim(),
        base_url: baseUrl.trim() || null,
        credentials: { api_key: apiKey },
      });
      setDisplayName("");
      setCatalogId("");
      setBaseUrl("");
      setApiKey("");
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Provider 创建失败");
    } finally {
      setSaving(false);
    }
  }

  function beginEdit(provider: AIProvider) {
    setEditingId(provider.id);
    setEditName(provider.display_name);
    setEditBaseUrl(provider.base_url ?? "");
    setEditStatus(provider.status);
    setReplacementKey("");
    setError("");
  }

  async function saveProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingId) return;
    if (
      editStatus === "disabled" &&
      providers.find((item) => item.id === editingId)?.status === "active" &&
      !window.confirm(
        "确定停用此 Provider 吗？停用后新任务将无法选择该 Provider。",
      )
    ) {
      return;
    }
    setSaving(true);
    setError("");
    try {
      await updateAIProvider(organizationId, editingId, {
        display_name: editName.trim(),
        base_url: editBaseUrl.trim() || null,
        ...(editStatus === "active" || editStatus === "disabled"
          ? { status: editStatus }
          : {}),
        ...(replacementKey.trim()
          ? { credentials: { api_key: replacementKey } }
          : {}),
      });
      setReplacementKey("");
      setEditingId("");
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Provider 更新失败");
    } finally {
      setSaving(false);
    }
  }

  async function revoke(provider: AIProvider) {
    if (
      !window.confirm(
        `确定撤销“${provider.display_name}”的凭据吗？撤销后新执行将无法使用该凭据。`,
      )
    ) {
      return;
    }
    setSaving(true);
    setError("");
    try {
      await revokeAIProviderCredentials(organizationId, provider.id);
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "凭据撤销失败");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="ai-config-provider-management">
      {error ? (
        <div className="ai-config-state error-state" role="alert">
          {error}
        </div>
      ) : null}
      {canManage ? (
        <form className="dashboard-section" onSubmit={createProvider}>
          <div className="ai-config-section-heading">
            <h2>新增 Provider</h2>
            <span>凭据仅提交，不会回显</span>
          </div>
          <label>
            Provider 类型
            <select
              required
              value={catalogId}
              onChange={(event) => setCatalogId(event.target.value)}
            >
              <option value="">请选择 Provider 类型</option>
              {catalog
                .filter((item) => item.is_enabled)
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.display_name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            显示名称
            <input
              required
              maxLength={120}
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
            />
          </label>
          <label>
            Base URL（可选）
            <input
              maxLength={2048}
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              placeholder="https://api.example.com/v1"
            />
          </label>
          <label>
            API Key
            <input
              required
              type="password"
              autoComplete="new-password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
            />
          </label>
          <button
            type="submit"
            className="primary-button"
            disabled={
              saving || !catalogId || !displayName.trim() || !apiKey.trim()
            }
          >
            {saving ? "提交中…" : "创建 Provider"}
          </button>
        </form>
      ) : null}

      <section className="dashboard-section">
        <div className="ai-config-section-heading">
          <h2>Provider 管理</h2>
          <span>{providers.length} 个</span>
        </div>
        {!providers.length ? (
          <StateMessage>当前组织暂无 Provider 配置。</StateMessage>
        ) : (
          <div className="ai-config-table-wrap">
            <table className="ai-config-table">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>类型</th>
                  <th>Base URL</th>
                  <th>状态</th>
                  <th>凭据</th>
                  {canManage ? <th>操作</th> : null}
                </tr>
              </thead>
              <tbody>
                {providers.map((provider) => {
                  const catalogName =
                    catalog.find(
                      (item) => item.id === provider.provider_catalog_id,
                    )?.display_name ?? provider.provider_catalog_id;
                  return (
                    <tr key={provider.id}>
                      <td>{provider.display_name}</td>
                      <td>{catalogName}</td>
                      <td>{provider.base_url || "使用默认地址"}</td>
                      <td>{providerStatusLabel(provider.status)}</td>
                      <td>
                        {!provider.credential_configured
                          ? "未配置"
                          : provider.credential_revoked_at
                            ? "已撤销"
                            : "已配置"}
                      </td>
                      {canManage ? (
                        <td>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={saving}
                            onClick={() => beginEdit(provider)}
                          >
                            编辑
                          </button>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={
                              saving ||
                              !provider.credential_configured ||
                              Boolean(provider.credential_revoked_at)
                            }
                            onClick={() => void revoke(provider)}
                          >
                            撤销凭据
                          </button>
                        </td>
                      ) : null}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {canManage && editingId ? (
        <form className="dashboard-section" onSubmit={saveProvider}>
          <div className="ai-config-section-heading">
            <h2>编辑 Provider</h2>
            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                setEditingId("");
                setReplacementKey("");
              }}
            >
              取消
            </button>
          </div>
          <label>
            显示名称
            <input
              required
              maxLength={120}
              value={editName}
              onChange={(event) => setEditName(event.target.value)}
            />
          </label>
          <label>
            Base URL
            <input
              maxLength={2048}
              value={editBaseUrl}
              onChange={(event) => setEditBaseUrl(event.target.value)}
            />
          </label>
          <label>
            状态
            <select
              value={editStatus}
              onChange={(event) => setEditStatus(event.target.value)}
            >
              <option value="active">启用</option>
              <option value="disabled">停用</option>
              <option value="error" disabled>
                异常（保持原状态）
              </option>
            </select>
          </label>
          <label>
            替换 API Key（留空则不修改）
            <input
              type="password"
              autoComplete="new-password"
              value={replacementKey}
              onChange={(event) => setReplacementKey(event.target.value)}
            />
          </label>
          <button
            type="submit"
            className="primary-button"
            disabled={saving || !editName.trim()}
          >
            {saving ? "保存中…" : "保存修改"}
          </button>
        </form>
      ) : null}
    </div>
  );
}

function ModelManagementPanel({
  organizationId,
  models,
  providers,
  catalog,
  canManage,
  onRefresh,
}: {
  organizationId: string;
  models: AIModel[];
  providers: AIProvider[];
  catalog: ProviderCatalog[];
  canManage: boolean;
  onRefresh: () => Promise<void>;
}) {
  const [providerId, setProviderId] = useState("");
  const [modelCode, setModelCode] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [parametersText, setParametersText] = useState("{}");
  const [capabilitiesText, setCapabilitiesText] = useState("{}");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editParameters, setEditParameters] = useState("{}");
  const [editCapabilities, setEditCapabilities] = useState("{}");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const isProviderReady = (providerId: string) => {
    const provider = providers.find((item) => item.id === providerId);
    if (!provider) return false;
    const providerCatalog = catalog.find(
      (item) => item.id === provider.provider_catalog_id,
    );
    return (
      provider.status === "active" &&
      providerCatalog?.is_enabled === true &&
      provider.credential_configured &&
      !provider.credential_revoked_at &&
      Boolean(provider.base_url)
    );
  };
  const availableProviders = providers.filter((provider) => {
    const providerCatalog = catalog.find(
      (item) => item.id === provider.provider_catalog_id,
    );
    return (
      provider.status === "active" &&
      providerCatalog?.is_enabled === true &&
      provider.credential_configured &&
      !provider.credential_revoked_at &&
      Boolean(provider.base_url)
    );
  });
  const parseObject = (value: string): Record<string, unknown> => {
    const parsed: unknown = JSON.parse(value);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("参数和能力配置必须是 JSON 对象。");
    }
    return parsed as Record<string, unknown>;
  };

  const createModel = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      await createAIModel(organizationId, {
        provider_config_id: providerId,
        model_code: modelCode.trim(),
        display_name: displayName.trim(),
        parameters: parseObject(parametersText),
        capabilities: parseObject(capabilitiesText),
      });
      setModelCode("");
      setDisplayName("");
      setParametersText("{}");
      setCapabilitiesText("{}");
      await onRefresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建 Model 失败。");
    } finally {
      setSaving(false);
    }
  };

  const beginEdit = (model: AIModel) => {
    setEditingId(model.id);
    setEditName(model.display_name);
    setEditParameters(JSON.stringify(model.parameters ?? {}, null, 2));
    setEditCapabilities(JSON.stringify(model.capabilities ?? {}, null, 2));
    setError("");
  };

  const saveModel = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editingId) return;
    setSaving(true);
    setError("");
    try {
      await updateAIModel(organizationId, editingId, {
        display_name: editName.trim(),
        parameters: parseObject(editParameters),
        capabilities: parseObject(editCapabilities),
      });
      setEditingId(null);
      await onRefresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "保存 Model 失败。");
    } finally {
      setSaving(false);
    }
  };

  const toggleModel = async (model: AIModel) => {
    setSaving(true);
    setError("");
    try {
      await updateAIModel(organizationId, model.id, {
        is_enabled: !model.is_enabled,
      });
      await onRefresh();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "更新 Model 状态失败。",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="dashboard-section">
      <div className="ai-config-section-heading">
        <h2>Model 管理</h2>
        <span>{models.length} 个</span>
      </div>
      {canManage ? (
        <form className="ai-config-form" onSubmit={createModel}>
          <h3>新增 Model</h3>
          <label>
            所属 Provider
            <select
              required
              value={providerId}
              onChange={(event) => setProviderId(event.target.value)}
            >
              <option value="">请选择可用 Provider</option>
              {availableProviders.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {provider.display_name}
                </option>
              ))}
            </select>
          </label>
          {!availableProviders.length ? (
            <p>
              没有满足启用状态、Catalog、凭据和 Base URL 要求的 Provider，
              暂时无法新增 Model。
            </p>
          ) : null}
          <label>
            模型编码
            <input
              required
              maxLength={160}
              value={modelCode}
              onChange={(event) => setModelCode(event.target.value)}
            />
          </label>
          <label>
            显示名称
            <input
              required
              maxLength={120}
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
            />
          </label>
          <label>
            参数配置（JSON 对象）
            <textarea
              rows={4}
              value={parametersText}
              onChange={(event) => setParametersText(event.target.value)}
            />
          </label>
          <label>
            能力配置（JSON 对象）
            <textarea
              rows={4}
              value={capabilitiesText}
              onChange={(event) => setCapabilitiesText(event.target.value)}
            />
          </label>
          <button
            type="submit"
            className="primary-button"
            disabled={
              saving || !providerId || !modelCode.trim() || !displayName.trim()
            }
          >
            {saving ? "处理中…" : "创建 Model"}
          </button>
        </form>
      ) : (
        <p className="ai-config-readonly-note">
          Model 写入能力未开放或能力查询不可用，当前为只读模式。
        </p>
      )}
      {error ? <p role="alert">{error}</p> : null}
      {!models.length ? (
        <StateMessage>当前组织暂无 Model 配置。</StateMessage>
      ) : (
        <div className="ai-config-table-wrap">
          <table className="ai-config-table">
            <thead>
              <tr>
                <th>名称</th>
                <th>模型编码</th>
                <th>所属 Provider</th>
                <th>状态</th>
                {canManage ? <th>操作</th> : null}
              </tr>
            </thead>
            <tbody>
              {models.map((model) => (
                <tr key={model.id}>
                  <td>{model.display_name}</td>
                  <td>
                    <code>{model.model_code}</code>
                  </td>
                  <td>
                    {providers.find(
                      (item) => item.id === model.provider_config_id,
                    )?.display_name ?? model.provider_config_id}
                    <small>
                      {isProviderReady(model.provider_config_id)
                        ? "Provider 可用"
                        : "Provider 不可用"}
                    </small>
                  </td>
                  <td>{model.is_enabled ? "已启用" : "已停用"}</td>
                  {canManage ? (
                    <td>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => beginEdit(model)}
                        disabled={saving}
                      >
                        编辑
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => void toggleModel(model)}
                        disabled={
                          saving ||
                          (!model.is_enabled &&
                            !isProviderReady(model.provider_config_id))
                        }
                      >
                        {model.is_enabled ? "停用" : "启用"}
                      </button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editingId && canManage ? (
        <form className="ai-config-form" onSubmit={saveModel}>
          <h3>编辑 Model</h3>
          <p>Provider 归属和模型编码不可修改；需要更换时请新建 Model。</p>
          <label>
            显示名称
            <input
              required
              maxLength={120}
              value={editName}
              onChange={(event) => setEditName(event.target.value)}
            />
          </label>
          <label>
            参数配置（JSON 对象）
            <textarea
              rows={4}
              value={editParameters}
              onChange={(event) => setEditParameters(event.target.value)}
            />
          </label>
          <label>
            能力配置（JSON 对象）
            <textarea
              rows={4}
              value={editCapabilities}
              onChange={(event) => setEditCapabilities(event.target.value)}
            />
          </label>
          <button
            type="submit"
            className="primary-button"
            disabled={saving || !editName.trim()}
          >
            {saving ? "保存中…" : "保存修改"}
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setEditingId(null)}
          >
            取消
          </button>
        </form>
      ) : null}
    </section>
  );
}

function Workspace({ organizationId }: { organizationId: string }) {
  const [tab, setTab] = useState<Tab>("overview");
  const [action, setAction] = useState("");
  const [resourceType, setResourceType] = useState("");
  const [cursorStack, setCursorStack] = useState<(string | undefined)[]>([
    undefined,
  ]);
  const cursor = cursorStack[cursorStack.length - 1];

  const catalog = useQuery({
    queryKey: ["ai-config-provider-catalog"],
    queryFn: listProviderCatalog,
  });
  const capabilities = useQuery({
    queryKey: ["ai-config-capabilities", organizationId],
    queryFn: () => getAIConfigurationCapabilities(organizationId),
    retry: false,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const canManageProvider =
    capabilities.isSuccess &&
    !capabilities.isFetching &&
    capabilities.data.data.provider;
  const canManageModel =
    capabilities.isSuccess &&
    !capabilities.isFetching &&
    capabilities.data.data.model;
  const canManagePrompt =
    capabilities.isSuccess &&
    !capabilities.isFetching &&
    capabilities.data.data.prompt;
  const providers = useQuery({
    queryKey: ["ai-config-providers", organizationId],
    queryFn: () => listAIProviders(organizationId),
  });
  const models = useQuery({
    queryKey: ["ai-config-models", organizationId],
    queryFn: () => listAIModels(organizationId),
  });
  const prompts = useQuery({
    queryKey: ["ai-config-prompts", organizationId],
    queryFn: () => listPromptTemplates(organizationId),
  });
  const audit = useQuery({
    queryKey: ["ai-config-audit", organizationId, action, resourceType, cursor],
    queryFn: () =>
      listConfigurationAudit(organizationId, {
        action: action || undefined,
        resource_type: resourceType || undefined,
        cursor,
        limit: 25,
      }),
    enabled: tab === "audit" || tab === "overview",
  });

  const loading =
    catalog.isPending ||
    providers.isPending ||
    models.isPending ||
    prompts.isPending;
  const failed = catalog.isError
    ? catalog
    : providers.isError
      ? providers
      : models.isError
        ? models
        : prompts.isError
          ? prompts
          : null;
  const providerRows = providers.data?.data ?? [];
  const modelRows = models.data?.data ?? [];
  const promptRows = prompts.data?.data ?? [];
  const catalogRows = catalog.data?.data ?? [];
  const auditRows = audit.data?.data ?? [];
  const resetAudit = () => {
    setAction("");
    setResourceType("");
    setCursorStack([undefined]);
  };

  return (
    <section className="dashboard-page ai-configuration-page">
      <div className="welcome ai-config-welcome">
        <small>AI PLATFORM CONFIGURATION</small>
        <h1>AI 配置中心</h1>
        <p>查看当前组织的 Provider、Model、Prompt 配置及变更审计。</p>
        <div className="ai-config-readonly-note">
          <span>
            {canManageProvider || canManageModel
              ? "配置管理能力已开放"
              : "只读模式"}
          </span>
          Provider：{canManageProvider ? "可管理" : "只读"}； Model：
          {canManageModel ? "可管理" : "只读"}；Prompt：
          {canManagePrompt ? "可管理" : "只读"}。 不提供 Provider
          连通性测试。
        </div>
      </div>

      <nav className="ai-config-tabs" aria-label="AI 配置中心页面">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            className={tab === item.id ? "active" : ""}
            aria-current={tab === item.id ? "page" : undefined}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {loading ? (
        <LoadingState />
      ) : failed ? (
        <ErrorState
          error={failed.error}
          retry={() => {
            void catalog.refetch();
            void providers.refetch();
            void models.refetch();
            void prompts.refetch();
          }}
        />
      ) : (
        <>
          {tab === "overview" ? (
            <>
              <div className="ai-config-stat-grid">
                <article>
                  <small>Provider</small>
                  <strong>{providerRows.length}</strong>
                  <span>
                    {
                      providerRows.filter((item) => item.status === "active")
                        .length
                    }{" "}
                    个启用
                  </span>
                </article>
                <article>
                  <small>Model</small>
                  <strong>{modelRows.length}</strong>
                  <span>
                    {modelRows.filter((item) => item.is_enabled).length} 个启用
                  </span>
                </article>
                <article>
                  <small>Prompt 模板</small>
                  <strong>{promptRows.length}</strong>
                  <span>
                    {promptRows.filter((item) => item.is_enabled).length} 个启用
                  </span>
                </article>
                <article>
                  <small>凭据状态</small>
                  <strong>
                    {
                      providerRows.filter(
                        (item) =>
                          item.credential_configured &&
                          !item.credential_revoked_at,
                      ).length
                    }
                  </strong>
                  <span>已配置且未撤销</span>
                </article>
              </div>
              <section className="dashboard-section">
                <div className="ai-config-section-heading">
                  <h2>最近配置变更</h2>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => setTab("audit")}
                  >
                    查看全部审计
                  </button>
                </div>
                {audit.isPending ? (
                  <LoadingState />
                ) : audit.isError ? (
                  <ErrorState
                    error={audit.error}
                    retry={() => void audit.refetch()}
                  />
                ) : (
                  <AuditTable events={auditRows.slice(0, 5)} />
                )}
              </section>
            </>
          ) : null}

          {tab === "providers" ? (
            <ProviderManagementPanel
              organizationId={organizationId}
              providers={providerRows}
              catalog={catalogRows}
              canManage={canManageProvider}
              onRefresh={async () => {
                await Promise.all([providers.refetch(), catalog.refetch()]);
              }}
            />
          ) : null}

          {tab === "models" ? (
            <ModelManagementPanel
              organizationId={organizationId}
              models={modelRows}
              providers={providerRows}
              catalog={catalogRows}
              canManage={canManageModel}
              onRefresh={async () => {
                await Promise.all([models.refetch(), providers.refetch()]);
              }}
            />
          ) : null}

          {tab === "prompts" ? (
            <PromptPanel
              organizationId={organizationId}
              prompts={promptRows}
              canManage={canManagePrompt}
              onRefresh={async () => {
                await prompts.refetch();
              }}
            />
          ) : null}

          {tab === "audit" ? (
            <section className="dashboard-section">
              <div className="ai-config-section-heading">
                <h2>配置变更审计</h2>
                <span>只读记录</span>
              </div>
              <div className="ai-config-filters">
                <label>
                  操作类型
                  <select
                    value={action}
                    onChange={(event) => {
                      setAction(event.target.value);
                      setCursorStack([undefined]);
                    }}
                  >
                    <option value="">全部操作</option>
                    <option value="provider.created">Provider 创建</option>
                    <option value="provider.updated">Provider 更新</option>
                    <option value="provider.enabled">Provider 启用</option>
                    <option value="provider.disabled">Provider 停用</option>
                    <option value="provider.credentials.replaced">
                      凭据替换
                    </option>
                    <option value="provider.credentials.revoked">
                      凭据撤销
                    </option>
                    <option value="model.created">Model 创建</option>
                    <option value="model.updated">Model 更新</option>
                    <option value="model.enabled">Model 启用</option>
                    <option value="model.disabled">Model 停用</option>
                    <option value="prompt_template.created">
                      Prompt 模板创建
                    </option>
                    <option value="prompt_template.updated">
                      Prompt 模板更新
                    </option>
                    <option value="prompt_version.created">
                      Prompt 版本创建
                    </option>
                  </select>
                </label>
                <label>
                  资源类型
                  <select
                    value={resourceType}
                    onChange={(event) => {
                      setResourceType(event.target.value);
                      setCursorStack([undefined]);
                    }}
                  >
                    <option value="">全部资源</option>
                    <option value="provider">Provider</option>
                    <option value="model">Model</option>
                    <option value="prompt_template">Prompt 模板</option>
                    <option value="prompt_version">Prompt 版本</option>
                  </select>
                </label>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={resetAudit}
                >
                  清除筛选
                </button>
              </div>
              {audit.isPending ? (
                <LoadingState />
              ) : audit.isError ? (
                <ErrorState
                  error={audit.error}
                  retry={() => void audit.refetch()}
                />
              ) : (
                <>
                  <AuditTable events={auditRows} />
                  <div className="ai-config-pagination">
                    <span>
                      当前页 {auditRows.length} 条记录 · 第 {cursorStack.length}{" "}
                      页
                    </span>
                    <div>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={cursorStack.length <= 1}
                        onClick={() =>
                          setCursorStack((items) => items.slice(0, -1))
                        }
                      >
                        上一页
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={!audit.data?.next_cursor}
                        onClick={() =>
                          setCursorStack((items) => [
                            ...items,
                            audit.data?.next_cursor ?? undefined,
                          ])
                        }
                      >
                        下一页
                      </button>
                    </div>
                  </div>
                </>
              )}
            </section>
          ) : null}
        </>
      )}
    </section>
  );
}

export function AIConfigurationPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const userId = useAuthStore((state) => state.user?.id);
  const permissions = useQuery({
    queryKey: ["organization-permissions", organizationId, userId],
    queryFn: () => getOrganizationPermissions(organizationId!),
    enabled: Boolean(organizationId),
    retry: false,
    staleTime: 0,
    refetchOnMount: "always",
  });

  if (!organizationId) {
    return (
      <section className="empty">
        <h1>AI 配置中心</h1>
        <p>请先选择组织。</p>
      </section>
    );
  }
  if (permissions.isPending || permissions.isFetching) {
    return (
      <section className="empty" role="status">
        <p>正在加载组织权限…</p>
      </section>
    );
  }
  if (
    !permissions.isSuccess ||
    permissions.isError ||
    !permissions.data?.data.permission_codes.includes("ai_config.read")
  ) {
    return (
      <section className="empty" role="alert">
        <h1>无权访问 AI 配置中心</h1>
        <p>当前组织未授予 ai_config.read 权限，或权限查询失败。</p>
      </section>
    );
  }
  return <Workspace key={organizationId} organizationId={organizationId} />;
}
