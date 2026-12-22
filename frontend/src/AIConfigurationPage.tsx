import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError } from "./api";
import {
  getPromptVersion,
  listAIModels,
  listAIProviders,
  listConfigurationAudit,
  listPromptTemplates,
  listPromptVersionMetadata,
  listProviderCatalog,
  type AuditEvent,
  type PromptTemplate,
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
}: {
  organizationId: string;
  prompts: PromptTemplate[];
}) {
  const [templateId, setTemplateId] = useState("");
  const [versionId, setVersionId] = useState("");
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

  return (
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
  const providerCatalogName = (id: string) =>
    catalogRows.find((item) => item.id === id)?.display_name ?? id;
  const providerName = (id: string) =>
    providerRows.find((item) => item.id === id)?.display_name ?? id;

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
          <span>只读模式</span>
          配置写入、凭据操作和 Provider 连通性测试均未开放。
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
            <section className="dashboard-section">
              <div className="ai-config-section-heading">
                <h2>Provider 管理</h2>
                <span>{providerRows.length} 个</span>
              </div>
              {!providerRows.length ? (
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
                      </tr>
                    </thead>
                    <tbody>
                      {providerRows.map((item) => (
                        <tr key={item.id}>
                          <td>{item.display_name}</td>
                          <td>
                            {providerCatalogName(item.provider_catalog_id)}
                          </td>
                          <td>{item.base_url || "使用默认地址"}</td>
                          <td>
                            {providerStatusLabel(item.status)}
                          </td>
                          <td>
                            {!item.credential_configured
                              ? "未配置"
                              : item.credential_revoked_at
                                ? "已撤销"
                                : "已配置"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          ) : null}

          {tab === "models" ? (
            <section className="dashboard-section">
              <div className="ai-config-section-heading">
                <h2>Model 管理</h2>
                <span>{modelRows.length} 个</span>
              </div>
              {!modelRows.length ? (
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
                      </tr>
                    </thead>
                    <tbody>
                      {modelRows.map((item) => (
                        <tr key={item.id}>
                          <td>{item.display_name}</td>
                          <td>
                            <code>{item.model_code}</code>
                          </td>
                          <td>{providerName(item.provider_config_id)}</td>
                          <td>{item.is_enabled ? "已启用" : "已停用"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          ) : null}

          {tab === "prompts" ? (
            <PromptPanel organizationId={organizationId} prompts={promptRows} />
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
