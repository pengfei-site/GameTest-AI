import {
  BusinessPageHeader,
  BusinessPageToolbar,
  BusinessSplitLayout,
} from "./BusinessPageLayout";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useSearchParams } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import { RequirementClarificationWorkspace } from "./RequirementClarificationWorkspace";
import {
  createRequirementDocument,
  createRequirementVersion,
  uploadRequirementVersion,
  listRequirementDocuments,
  listRequirementVersions,
  listAIProviders,
  listAIModels,
  listPromptTemplates,
  listPromptVersions,
  listRequirementAnalyses,
  createRequirementAnalysisTask,
  type RequirementDocument,
  type RequirementAnalysis,
} from "./requirementApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "登录状态已失效，请重新登录。";
    }
    if (error.status === 403) {
      return "当前账号没有读取需求或组织 AI 配置的权限。";
    }
    if (error.status === 404) {
      return "项目或需求文档不存在，或你没有访问权限。";
    }
    if (error.status === 409) {
      return error.message || "当前操作与已有数据冲突，请刷新后重试。";
    }
    if (error.status === 422) {
      return error.message || "提交内容不符合要求，请检查输入。";
    }
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function RequirementStatus({
  status,
}: {
  status: RequirementDocument["status"];
}) {
  return (
    <span className={`project-status ${status}`}>
      {status === "active" ? "进行中" : "已归档"}
    </span>
  );
}

export function RequirementsPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const [projectId, setProjectId] = useState(
    () => searchParams.get("projectId") ?? "",
  );
  const [documentId, setDocumentId] = useState(
    () => searchParams.get("documentId") ?? "",
  );
  const [selectedVersionId, setSelectedVersionId] = useState(
    () => searchParams.get("versionId") ?? "",
  );
  const [showCreate, setShowCreate] = useState(false);
  const [documentSearch, setDocumentSearch] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [versionText, setVersionText] = useState("");
  const [filename, setFilename] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [showAnalysis, setShowAnalysis] = useState(() =>
    Boolean(searchParams.get("analysisId")),
  );
  const [modelConfigId, setModelConfigId] = useState("");
  const [promptTemplateId, setPromptTemplateId] = useState("");
  const [promptVersionId, setPromptVersionId] = useState("");
  const [selectedAnalysisId, setSelectedAnalysisId] = useState(
    () => searchParams.get("analysisId") ?? "",
  );
  const fileInputRef = useRef<HTMLInputElement>(null);
  const previousOrganizationId = useRef(organizationId);

  useEffect(() => {
    if (previousOrganizationId.current === organizationId) return;
    previousOrganizationId.current = organizationId;
    setProjectId("");
    setDocumentId("");
    setDocumentSearch("");
    setSelectedVersionId("");
    setShowCreate(false);
    setTitle("");
    setDescription("");
    setVersionText("");
    setFilename("");
    setSelectedFile(null);
    setShowAnalysis(false);
    setModelConfigId("");
    setPromptTemplateId("");
    setPromptVersionId("");
    setSelectedAnalysisId("");
  }, [organizationId]);

  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, "requirements-selector"],
    queryFn: () => listProjects(organizationId!, 1, 100),
    enabled: Boolean(organizationId),
  });

  useEffect(() => {
    if (!projectsQuery.isSuccess) return;
    const projects = projectsQuery.data?.data ?? [];
    if (!projectId || !projects.some((item) => item.id === projectId)) {
      setProjectId(projects[0]?.id ?? "");
    }
  }, [projectsQuery.data, projectId]);

  const previousProjectId = useRef(projectId);
  useEffect(() => {
    if (previousProjectId.current === projectId) return;
    previousProjectId.current = projectId;
    setDocumentId("");
    setDocumentSearch("");
    setSelectedVersionId("");
    setVersionText("");
    setFilename("");
    setSelectedFile(null);
    setShowAnalysis(false);
    setSelectedAnalysisId("");
  }, [projectId]);

  const documentsQuery = useQuery({
    queryKey: ["requirement-documents", organizationId, projectId],
    queryFn: () => listRequirementDocuments(projectId),
    enabled: Boolean(organizationId && projectId),
  });

  useEffect(() => {
    if (!documentsQuery.isSuccess) return;
    const documents = documentsQuery.data?.data ?? [];
    if (!documentId || !documents.some((item) => item.id === documentId)) {
      setDocumentId(documents[0]?.id ?? "");
    }
  }, [documentsQuery.data, documentId]);

  const versionsQuery = useQuery({
    queryKey: ["requirement-versions", organizationId, projectId, documentId],
    queryFn: () => listRequirementVersions(projectId, documentId),
    enabled: Boolean(organizationId && projectId && documentId),
  });

  const createDocumentMutation = useMutation({
    mutationFn: () =>
      createRequirementDocument(projectId, {
        title: title.trim(),
        description: description.trim() || null,
      }),
    onSuccess: async (response) => {
      await queryClient.invalidateQueries({
        queryKey: ["requirement-documents", organizationId, projectId],
      });
      setDocumentId(response.data.id);
      setTitle("");
      setDescription("");
      setShowCreate(false);
    },
  });

  const createVersionMutation = useMutation({
    mutationFn: () =>
      createRequirementVersion(projectId, documentId, {
        extracted_text: versionText.trim(),
        original_filename: filename.trim() || null,
        content_type: filename.trim() ? "text/plain" : null,
        parser_name: "manual-entry",
        parser_version: "1",
        parse_metadata: { source: "web-editor" },
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: [
          "requirement-versions",
          organizationId,
          projectId,
          documentId,
        ],
      });
      setVersionText("");
      setFilename("");
      setSelectedVersionId("");
    },
  });

  const uploadVersionMutation = useMutation({
    mutationFn: () => {
      if (!selectedFile) throw new Error("请先选择要上传的需求文件。");
      return uploadRequirementVersion(projectId, documentId, selectedFile);
    },
    onSuccess: async (response) => {
      await queryClient.invalidateQueries({
        queryKey: [
          "requirement-versions",
          organizationId,
          projectId,
          documentId,
        ],
      });
      setSelectedVersionId(response.data.id);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    },
  });

  function handleUploadFileChange(event: ChangeEvent<HTMLInputElement>) {
    setSelectedFile(event.currentTarget.files?.[0] ?? null);
  }

  function submitDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createDocumentMutation.mutate();
  }

  function submitVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createVersionMutation.mutate();
  }

  const projects = (projectsQuery.data?.data ?? []).filter(
    (item) => item.status === "active",
  );
  const documents = documentsQuery.data?.data ?? [];
  const selectedDocument = documents.find((item) => item.id === documentId);
  const versions = versionsQuery.data?.data;
  const firstVersion = versions?.[0];
  const selectedVersion =
    versions?.find((item) => item.id === selectedVersionId) ?? firstVersion;

  const previousAnalysisContext = useRef({
    documentId,
    versionId: selectedVersion?.id,
  });
  useEffect(() => {
    const previous = previousAnalysisContext.current;
    const documentChanged = previous.documentId !== documentId;
    const versionChanged = Boolean(
      previous.versionId && previous.versionId !== selectedVersion?.id,
    );
    previousAnalysisContext.current = {
      documentId,
      versionId: selectedVersion?.id,
    };
    if (documentChanged || versionChanged) {
      setShowAnalysis(false);
      setSelectedAnalysisId("");
    }
  }, [documentId, selectedVersion?.id]);

  const analysisWorkspaceEnabled =
    showAnalysis &&
    Boolean(
      organizationId &&
      projectId &&
      documentId &&
      selectedVersion?.parse_status === "succeeded",
    );

  const analysisProvidersQuery = useQuery({
    queryKey: ["ai-providers", organizationId, "requirement-analysis"],
    queryFn: () => listAIProviders(organizationId!),
    enabled: analysisWorkspaceEnabled && Boolean(organizationId),
  });
  const analysisModelsQuery = useQuery({
    queryKey: ["ai-models", organizationId, "requirement-analysis"],
    queryFn: () => listAIModels(organizationId!),
    enabled: analysisWorkspaceEnabled && Boolean(organizationId),
  });
  const analysisPromptsQuery = useQuery({
    queryKey: ["ai-prompts", organizationId, "requirement-analysis"],
    queryFn: () => listPromptTemplates(organizationId!),
    enabled: analysisWorkspaceEnabled && Boolean(organizationId),
  });
  const promptVersionsQuery = useQuery({
    queryKey: ["ai-prompt-versions", organizationId, promptTemplateId],
    queryFn: () => listPromptVersions(organizationId!, promptTemplateId),
    enabled:
      analysisWorkspaceEnabled && Boolean(organizationId && promptTemplateId),
  });
  const analysesQuery = useQuery({
    queryKey: ["requirement-analyses", organizationId, projectId, documentId],
    queryFn: () => listRequirementAnalyses(projectId, documentId),
    enabled: analysisWorkspaceEnabled,
    refetchInterval: (query) =>
      query.state.data?.data.some(
        (analysis) =>
          analysis.status === "queued" || analysis.status === "running",
      )
        ? 2000
        : false,
  });

  const activeProviders = (analysisProvidersQuery.data?.data ?? []).filter(
    (provider) =>
      provider.status === "active" && provider.credential_configured,
  );
  const availableModels = useMemo(
    () =>
      (analysisModelsQuery.data?.data ?? []).filter(
        (model) =>
          model.is_enabled &&
          activeProviders.some(
            (provider) => provider.id === model.provider_config_id,
          ),
      ),
    [activeProviders, analysisModelsQuery.data],
  );
  const availablePrompts = useMemo(
    () =>
      (analysisPromptsQuery.data?.data ?? []).filter(
        (prompt) =>
          prompt.is_enabled && prompt.business_type === "requirement_analysis",
      ),
    [analysisPromptsQuery.data],
  );

  useEffect(() => {
    if (!availableModels.some((model) => model.id === modelConfigId)) {
      setModelConfigId(availableModels[0]?.id ?? "");
    }
  }, [availableModels, modelConfigId]);

  useEffect(() => {
    if (!availablePrompts.some((prompt) => prompt.id === promptTemplateId)) {
      setPromptTemplateId(availablePrompts[0]?.id ?? "");
      setPromptVersionId("");
    }
  }, [availablePrompts, promptTemplateId]);

  useEffect(() => {
    const promptVersions = promptVersionsQuery.data?.data ?? [];
    if (!promptVersions.some((version) => version.id === promptVersionId)) {
      setPromptVersionId(promptVersions[0]?.id ?? "");
    }
  }, [promptVersionsQuery.data, promptVersionId]);

  const createAnalysisMutation = useMutation({
    mutationFn: () => {
      const resolvedVersion = selectedVersion ?? firstVersion;
      const resolvedModelConfigId = availableModels.some(
        (model) => model.id === modelConfigId,
      )
        ? modelConfigId
        : (availableModels[0]?.id ?? "");
      const promptVersions = promptVersionsQuery.data?.data ?? [];
      const resolvedPromptVersionId = promptVersions.some(
        (version) => version.id === promptVersionId,
      )
        ? promptVersionId
        : (promptVersions[0]?.id ?? "");
      if (
        !resolvedVersion ||
        !resolvedModelConfigId ||
        !resolvedPromptVersionId
      ) {
        throw new Error("请先选择可用的 AI 模型和需求分析 Prompt 版本。");
      }
      if (!globalThis.crypto?.randomUUID) {
        throw new Error(
          "当前浏览器不支持安全的幂等请求标识，请升级浏览器后重试。",
        );
      }
      return createRequirementAnalysisTask(
        projectId,
        documentId,
        resolvedVersion.id,
        {
          model_config_id: resolvedModelConfigId,
          prompt_version_id: resolvedPromptVersionId,
          analysis_schema_version: "2.0",
        },
        globalThis.crypto.randomUUID(),
      );
    },
    onSuccess: async (response) => {
      setSelectedAnalysisId(response.data.analysis.id);
      await queryClient.invalidateQueries({
        queryKey: [
          "requirement-analyses",
          organizationId,
          projectId,
          documentId,
        ],
      });
    },
  });

  const analyses = (analysesQuery.data?.data ?? []).filter(
    (analysis) => analysis.document_version_id === selectedVersion?.id,
  );
  const selectedAnalysis: RequirementAnalysis | undefined =
    analyses.find((analysis) => analysis.id === selectedAnalysisId) ??
    analyses[0];
  const analysisModules = selectedAnalysis
    ? selectedAnalysis.modules?.length
      ? selectedAnalysis.modules
      : (selectedAnalysis.analysis_result?.modules ?? [])
    : [];

  useEffect(() => {
    if (
      firstVersion &&
      !versions?.some((item) => item.id === selectedVersionId)
    ) {
      setSelectedVersionId(firstVersion.id);
    }
  }, [firstVersion, selectedVersionId, versions]);

  return (
    <section className="projects-page business-page-layout">
      <BusinessPageHeader
        eyebrow="WORKSPACE / REQUIREMENTS"
        title="需求管理"
        description="按项目管理需求文档，并保留每次提交的不可覆盖版本。"
        actions={
          <button
            type="button"
            className="primary-button"
            disabled={!projectId}
            onClick={() => setShowCreate((value) => !value)}
          >
            {showCreate ? "取消创建" : "新建需求文档"}
          </button>
        }
      />

      {!organizationId ? (
        <div className="project-panel empty-state">
          <h2>尚未选择组织</h2>
          <p>请先在页面顶部选择组织。</p>
        </div>
      ) : null}

      {organizationId && projectsQuery.isPending ? (
        <div className="project-panel" role="status">
          正在加载项目…
        </div>
      ) : null}
      {organizationId && projectsQuery.isError ? (
        <div className="project-panel error-state" role="alert">
          <h2>项目加载失败</h2>
          <p>{errorMessage(projectsQuery.error)}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void projectsQuery.refetch()}
          >
            重试
          </button>
        </div>
      ) : null}

      {organizationId &&
      !projectsQuery.isPending &&
      !projectsQuery.isError &&
      projects.length === 0 ? (
        <div className="project-panel empty-state">
          <h2>暂无可用项目</h2>
          <p>请先创建一个进行中的项目，再管理需求文档。</p>
        </div>
      ) : null}

      {projects.length > 0 ? (
        <BusinessPageToolbar
          label="需求项目上下文"
          className="project-panel requirement-context-panel"
        >
          <label>
            当前项目
            <select
              aria-label="需求所属项目"
              value={projectId}
              onChange={(event) => setProjectId(event.target.value)}
            >
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}（{project.key}）
                </option>
              ))}
            </select>
          </label>
        </BusinessPageToolbar>
      ) : null}

      {showCreate && projectId ? (
        <form className="project-panel project-form" onSubmit={submitDocument}>
          <h2>创建需求文档</h2>
          <label>
            文档标题
            <input
              required
              minLength={1}
              maxLength={240}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="例如：用户登录与身份验证需求"
            />
          </label>
          <label>
            文档说明
            <textarea
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="简要描述需求范围（选填）"
            />
          </label>
          {createDocumentMutation.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(createDocumentMutation.error)}
            </p>
          ) : null}
          <div className="form-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={() => setShowCreate(false)}
            >
              取消
            </button>
            <button
              type="submit"
              className="primary-button"
              disabled={createDocumentMutation.isPending || !title.trim()}
            >
              {createDocumentMutation.isPending ? "正在创建…" : "创建文档"}
            </button>
          </div>
        </form>
      ) : null}

      {projectId && documentsQuery.isPending ? (
        <div className="project-panel" role="status">
          正在加载需求文档…
        </div>
      ) : null}
      {projectId && documentsQuery.isError ? (
        <div className="project-panel error-state" role="alert">
          <h2>需求文档加载失败</h2>
          <p>{errorMessage(documentsQuery.error)}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void documentsQuery.refetch()}
          >
            重试
          </button>
        </div>
      ) : null}

      {projectId &&
      !documentsQuery.isPending &&
      !documentsQuery.isError &&
      documents.length === 0 ? (
        <div className="project-panel empty-state">
          <h2>这个项目还没有需求文档</h2>
          <p>创建文档后，可以持续追加需求内容版本。</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => setShowCreate(true)}
          >
            创建第一个需求文档
          </button>
        </div>
      ) : null}

      {documents.length > 0 ? (
        <BusinessSplitLayout
          className="requirement-workspace-layout"
          label="需求文档列表与详情"
        >
          <aside
            className="project-panel requirement-document-list"
            aria-label="需求文档列表"
          >
            <div className="requirement-document-list-heading">
              <div>
                <h2>需求文档</h2>
                <p>{documents.length} 份文档</p>
              </div>
            </div>
            <label className="requirement-document-search">
              <span>搜索文档</span>
              <input
                type="search"
                aria-label="搜索需求文档"
                value={documentSearch}
                onChange={(event) => setDocumentSearch(event.target.value)}
                placeholder="按文档名称或说明搜索"
              />
            </label>
            <div className="requirement-document-items">
              {documents
                .filter((document) => {
                  const query = documentSearch.trim().toLocaleLowerCase();
                  return (
                    !query ||
                    document.title.toLocaleLowerCase().includes(query) ||
                    (document.description ?? "")
                      .toLocaleLowerCase()
                      .includes(query)
                  );
                })
                .map((document) => (
                  <button
                    type="button"
                    key={document.id}
                    className="requirement-document-item"
                    aria-label={`需求文档：${document.title}`}
                    aria-pressed={documentId === document.id}
                    onClick={() => setDocumentId(document.id)}
                  >
                    <span className="requirement-document-item-heading">
                      <strong>{document.title}</strong>
                      <RequirementStatus status={document.status} />
                    </span>
                    <span className="requirement-document-item-description">
                      {document.description || "暂无文档说明"}
                    </span>
                  </button>
                ))}
              {documents.every((document) => {
                const query = documentSearch.trim().toLocaleLowerCase();
                return (
                  query &&
                  !document.title.toLocaleLowerCase().includes(query) &&
                  !(document.description ?? "")
                    .toLocaleLowerCase()
                    .includes(query)
                );
              }) ? (
                <p className="empty-state">
                  没有匹配的需求文档，请调整搜索条件。
                </p>
              ) : null}
            </div>
          </aside>
          {selectedDocument ? (
            <div
              className="project-panel requirement-detail-panel"
              role="region"
              aria-label="需求文档详情"
            >
              <div className="requirement-selected-document">
                <div>
                  <h2>{selectedDocument.title}</h2>
                  <p>{selectedDocument.description || "暂无文档说明"}</p>
                </div>
                <RequirementStatus status={selectedDocument.status} />
              </div>

              <div className="page-heading">
                <div>
                  <h2>文档版本</h2>
                  <p>每次提交都会生成新版本，历史内容不会被覆盖。</p>
                </div>
              </div>
              {versionsQuery.isPending ? (
                <p role="status">正在加载版本…</p>
              ) : null}
              {versionsQuery.isError ? (
                <div role="alert" className="error-state">
                  <p>{errorMessage(versionsQuery.error)}</p>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => void versionsQuery.refetch()}
                  >
                    重试
                  </button>
                </div>
              ) : null}
              {!versionsQuery.isPending &&
              !versionsQuery.isError &&
              (versionsQuery.data?.data.length ?? 0) === 0 ? (
                <p className="empty-state">尚无内容版本，请添加第一个版本。</p>
              ) : null}
              {versions && versions.length > 0 ? (
                <div className="requirement-version-layout">
                  <div
                    className="requirement-version-list"
                    aria-label="版本历史"
                  >
                    {versions.map((version) => (
                      <button
                        type="button"
                        className="requirement-version-item"
                        key={version.id}
                        aria-pressed={selectedVersion?.id === version.id}
                        onClick={() => setSelectedVersionId(version.id)}
                      >
                        <span className="requirement-version-item-heading">
                          <strong>版本 {version.version_no}</strong>
                          <span
                            className={`project-status ${
                              version.parse_status === "succeeded"
                                ? "active"
                                : "archived"
                            }`}
                          >
                            {version.parse_status === "succeeded"
                              ? "已保存"
                              : version.parse_status === "pending"
                                ? "待处理"
                                : version.parse_status === "queued"
                                  ? "排队中"
                                  : version.parse_status === "running"
                                    ? "处理中"
                                    : "处理失败"}
                          </span>
                        </span>
                        <span>{version.original_filename || "手动录入"}</span>
                        <small>{formatDate(version.created_at)}</small>
                      </button>
                    ))}
                  </div>
                  {selectedVersion ? (
                    <article className="requirement-version-detail">
                      <div className="requirement-version-detail-heading">
                        <div>
                          <h3>版本 {selectedVersion.version_no} 正文</h3>
                          <p>
                            {selectedVersion.original_filename || "手动录入"}
                            {selectedVersion.content_type
                              ? ` · ${selectedVersion.content_type}`
                              : ""}
                          </p>
                        </div>
                        <span className="project-status active">
                          不可变历史
                        </span>
                      </div>
                      <pre className="requirement-version-content">
                        {selectedVersion.extracted_text}
                      </pre>
                      <div className="requirement-version-hash">
                        <span>SHA-256</span>
                        <code>{selectedVersion.content_sha256}</code>
                      </div>
                    </article>
                  ) : null}
                </div>
              ) : null}
              <form className="project-form" onSubmit={submitVersion}>
                <h3>追加新版本</h3>
                <label>
                  来源文件名（选填）
                  <input
                    maxLength={255}
                    value={filename}
                    onChange={(event) => setFilename(event.target.value)}
                    placeholder="例如：登录需求说明.txt"
                  />
                </label>
                <label>
                  需求正文
                  <textarea
                    required
                    rows={8}
                    value={versionText}
                    onChange={(event) => setVersionText(event.target.value)}
                    placeholder="粘贴本版本的完整需求文本。提交后将生成新的不可变版本。"
                  />
                </label>
                {createVersionMutation.isError ? (
                  <p className="form-error" role="alert">
                    {errorMessage(createVersionMutation.error)}
                  </p>
                ) : null}
                <div className="form-actions">
                  <button
                    type="submit"
                    className="primary-button"
                    disabled={
                      createVersionMutation.isPending || !versionText.trim()
                    }
                  >
                    {createVersionMutation.isPending
                      ? "正在保存…"
                      : "保存为新版本"}
                  </button>
                </div>
              </form>
              <form
                className="project-form"
                aria-label="上传需求文件"
                onSubmit={(event) => {
                  event.preventDefault();
                  uploadVersionMutation.mutate();
                }}
              >
                <h3>上传需求文件并解析</h3>
                <p>支持 PDF、DOCX、TXT 和 Markdown，单个文件最大 25 MiB。</p>
                <label>
                  选择文件
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".pdf,.docx,.txt,.md"
                    required
                    onChange={handleUploadFileChange}
                  />
                </label>
                <p
                  className="selected-upload-filename"
                  role="status"
                  aria-live="polite"
                >
                  {selectedFile
                    ? `已选择文件：${selectedFile.name}`
                    : "尚未选择文件"}
                </p>
                {uploadVersionMutation.isError ? (
                  <p className="form-error" role="alert">
                    {errorMessage(uploadVersionMutation.error)}
                  </p>
                ) : null}
                <div className="form-actions">
                  <button
                    type="submit"
                    className="primary-button"
                    disabled={uploadVersionMutation.isPending || !selectedFile}
                  >
                    {uploadVersionMutation.isPending
                      ? "正在上传并解析…"
                      : "上传并创建版本"}
                  </button>
                </div>
              </form>
              {selectedVersion?.parse_status === "succeeded" ? (
                <section
                  className="project-form requirement-analysis-workspace"
                  aria-label="需求分析工作区"
                >
                  <div className="page-heading">
                    <div>
                      <h3>AI 需求分析</h3>
                      <p>
                        基于当前选中的不可变需求版本创建分析任务，并查看分析修订结果。
                      </p>
                    </div>
                    <button
                      type="button"
                      className="secondary-button"
                      aria-expanded={showAnalysis}
                      onClick={() => setShowAnalysis((visible) => !visible)}
                    >
                      {showAnalysis ? "收起分析工作区" : "打开分析工作区"}
                    </button>
                  </div>
                  {showAnalysis ? (
                    <>
                      {analysisProvidersQuery.isError ||
                      analysisModelsQuery.isError ||
                      analysisPromptsQuery.isError ? (
                        <p className="form-error" role="alert">
                          {errorMessage(
                            analysisProvidersQuery.error ??
                              analysisModelsQuery.error ??
                              analysisPromptsQuery.error,
                          )}
                        </p>
                      ) : null}
                      {analysisProvidersQuery.isPending ||
                      analysisModelsQuery.isPending ||
                      analysisPromptsQuery.isPending ? (
                        <p role="status">正在加载组织 AI 配置…</p>
                      ) : null}
                      {!analysisProvidersQuery.isPending &&
                      !analysisModelsQuery.isPending &&
                      !analysisPromptsQuery.isPending &&
                      availableModels.length === 0 ? (
                        <p className="empty-state">
                          当前组织没有可用的 AI
                          模型。请先配置启用状态正常且凭据已配置的 Provider 和
                          Model。
                        </p>
                      ) : null}
                      {!analysisPromptsQuery.isPending &&
                      !analysisPromptsQuery.isError &&
                      availablePrompts.length === 0 ? (
                        <p className="empty-state">
                          当前组织没有启用的需求分析 Prompt
                          模板，暂时不能发起分析。
                        </p>
                      ) : null}
                      {availableModels.length > 0 &&
                      availablePrompts.length > 0 ? (
                        <div className="form-grid">
                          <label>
                            AI 模型
                            <select
                              aria-label="需求分析 AI 模型"
                              value={modelConfigId}
                              onChange={(event) =>
                                setModelConfigId(event.target.value)
                              }
                            >
                              {availableModels.map((model) => (
                                <option key={model.id} value={model.id}>
                                  {model.display_name}（{model.model_code}）
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            需求分析 Prompt
                            <select
                              aria-label="需求分析 Prompt 模板"
                              value={promptTemplateId}
                              onChange={(event) =>
                                setPromptTemplateId(event.target.value)
                              }
                            >
                              {availablePrompts.map((prompt) => (
                                <option key={prompt.id} value={prompt.id}>
                                  {prompt.name}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Prompt 版本
                            <select
                              aria-label="需求分析 Prompt 版本"
                              value={promptVersionId}
                              onChange={(event) =>
                                setPromptVersionId(event.target.value)
                              }
                              disabled={
                                promptVersionsQuery.isPending ||
                                !promptVersionsQuery.data?.data.length
                              }
                            >
                              {(promptVersionsQuery.data?.data ?? []).map(
                                (version) => (
                                  <option key={version.id} value={version.id}>
                                    V{version.version_no}
                                  </option>
                                ),
                              )}
                            </select>
                          </label>
                          {promptVersionsQuery.isError ? (
                            <p className="form-error" role="alert">
                              {errorMessage(promptVersionsQuery.error)}
                            </p>
                          ) : null}
                          {promptVersionsQuery.data?.data.length === 0 ? (
                            <p className="empty-state">
                              该 Prompt 模板尚无可用版本。
                            </p>
                          ) : null}
                        </div>
                      ) : null}
                      {createAnalysisMutation.isError ? (
                        <p className="form-error" role="alert">
                          {errorMessage(createAnalysisMutation.error)}
                        </p>
                      ) : null}
                      <div className="form-actions">
                        <button
                          type="button"
                          className="primary-button"
                          disabled={
                            createAnalysisMutation.isPending ||
                            !modelConfigId ||
                            !promptVersionId ||
                            availableModels.length === 0 ||
                            availablePrompts.length === 0
                          }
                          onClick={() => createAnalysisMutation.mutate()}
                        >
                          {createAnalysisMutation.isPending
                            ? "正在创建分析任务…"
                            : "开始分析当前版本"}
                        </button>
                      </div>
                      <div className="requirement-analysis-history">
                        <h4>分析修订历史</h4>
                        {analysesQuery.isPending ? (
                          <p role="status">正在加载分析记录…</p>
                        ) : null}
                        {analysesQuery.isError ? (
                          <p className="form-error" role="alert">
                            {errorMessage(analysesQuery.error)}
                          </p>
                        ) : null}
                        {analyses.map((analysis) => (
                          <button
                            type="button"
                            key={analysis.id}
                            className="requirement-version-item"
                            aria-pressed={selectedAnalysis?.id === analysis.id}
                            onClick={() => setSelectedAnalysisId(analysis.id)}
                          >
                            <strong>分析修订 {analysis.revision_no}</strong>
                            <span>
                              {analysis.status === "queued"
                                ? "排队中"
                                : analysis.status === "running"
                                  ? "分析中"
                                  : analysis.status === "succeeded"
                                    ? "已完成"
                                    : analysis.status === "failed"
                                      ? "失败"
                                      : "已取消"}
                            </span>
                            <small>{formatDate(analysis.created_at)}</small>
                          </button>
                        ))}
                        {!analysesQuery.isPending &&
                        !analysesQuery.isError &&
                        analyses.length === 0 ? (
                          <p className="empty-state">当前版本尚无分析记录。</p>
                        ) : null}
                        {selectedAnalysis ? (
                          <article className="requirement-version-detail">
                            <h4>分析修订 {selectedAnalysis.revision_no}</h4>
                            <p>
                              状态：
                              {selectedAnalysis.status === "queued"
                                ? "排队中"
                                : selectedAnalysis.status === "running"
                                  ? "分析中"
                                  : selectedAnalysis.status === "succeeded"
                                    ? "已完成"
                                    : selectedAnalysis.status === "failed"
                                      ? "失败"
                                      : "已取消"}
                            </p>
                            {selectedAnalysis.status === "succeeded" &&
                            selectedAnalysis.analysis_result ? (
                              <>
                                {typeof selectedAnalysis.analysis_result
                                  .summary === "string" ? (
                                  <p className="requirement-analysis-summary">
                                    {selectedAnalysis.analysis_result.summary}
                                  </p>
                                ) : null}
                                <section
                                  className="requirement-analysis-module-summary"
                                  aria-label="分析模块与业务规则"
                                >
                                  <h5>功能模块</h5>
                                  {analysisModules.length ? (
                                    <ul>
                                      {analysisModules.map((module) => (
                                        <li key={module.module_id}>
                                          <strong>{module.module_name}</strong>
                                          <span>（{module.module_key}）</span>
                                          {module.is_other ? (
                                            <span> · 默认归属</span>
                                          ) : null}
                                        </li>
                                      ))}
                                    </ul>
                                  ) : (
                                    <p>此历史分析没有模块快照。</p>
                                  )}
                                  <h5>业务规则</h5>
                                  {selectedAnalysis.analysis_result
                                    .business_rules?.length ? (
                                    <ul>
                                      {selectedAnalysis.analysis_result.business_rules.map(
                                        (rule) => {
                                          const module =
                                            analysisModules.find(
                                              (item) =>
                                                (rule.module_id &&
                                                  item.module_id ===
                                                    rule.module_id) ||
                                                (rule.module_key &&
                                                  item.module_key ===
                                                    rule.module_key),
                                            ) ??
                                            (() => {
                                              const primaryModules =
                                                analysisModules.filter(
                                                  (item) => !item.is_other,
                                                );
                                              return primaryModules.length === 1
                                                ? primaryModules[0]
                                                : undefined;
                                            })();
                                          return (
                                            <li key={rule.rule_id}>
                                              <strong>{rule.rule_id}</strong>
                                              <p>{rule.rule_text}</p>
                                              <small>
                                                所属模块：
                                                {module?.module_name ??
                                                  rule.module_key}
                                              </small>
                                            </li>
                                          );
                                        },
                                      )}
                                    </ul>
                                  ) : (
                                    <p>本次分析没有提取业务规则。</p>
                                  )}
                                </section>
                                <pre className="requirement-version-content">
                                  {JSON.stringify(
                                    selectedAnalysis.analysis_result,
                                    null,
                                    2,
                                  )}
                                </pre>
                              </>
                            ) : null}
                            {selectedAnalysis.status === "failed" ? (
                              <p className="form-error">
                                本次分析未成功。请检查任务记录后重新发起分析。
                              </p>
                            ) : null}
                            <div className="requirement-version-hash">
                              <span>来源版本 SHA-256</span>
                              <code>
                                {selectedAnalysis.source_content_sha256}
                              </code>
                            </div>
                            <RequirementClarificationWorkspace
                              projectId={projectId}
                              analysis={selectedAnalysis}
                            />
                          </article>
                        ) : null}
                      </div>
                    </>
                  ) : null}
                </section>
              ) : null}
            </div>
          ) : (
            <div className="project-panel empty-state requirement-no-selection">
              <h2>选择一份需求文档</h2>
              <p>从左侧列表选择文档，查看版本、分析和澄清信息。</p>
            </div>
          )}
        </BusinessSplitLayout>
      ) : null}
    </section>
  );
}
