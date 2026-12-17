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
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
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
  listRequirementQuestions,
  listRequirementQuestionEvents,
  appendRequirementResolutionEvent,
  createRequirementAnalysisTask,
  type RequirementDocument,
  type RequirementAnalysis,
  type RequirementQuestion,
  type RequirementResolutionEvent,
  type RequirementResolutionEventInput,
} from "./requirementApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "登录状态已失效，请重新登录。";
    }
    if (error.status === 403) {
      return "当前账号没有执行此操作的权限，请检查项目需求读取/澄清权限及组织 AI 配置读取权限。";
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

function createSecureIdempotencyKey() {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi?.randomUUID) {
    return cryptoApi.randomUUID();
  }
  if (!cryptoApi?.getRandomValues) {
    throw new Error(
      "当前环境无法生成安全的幂等请求标识，请在支持安全随机数的浏览器环境中重试。",
    );
  }

  const bytes = cryptoApi.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0"));
  return [
    hex.slice(0, 4).join(""),
    hex.slice(4, 6).join(""),
    hex.slice(6, 8).join(""),
    hex.slice(8, 10).join(""),
    hex.slice(10, 16).join(""),
  ].join("-");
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
  const [projectId, setProjectId] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [versionText, setVersionText] = useState("");
  const [filename, setFilename] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [showAnalysis, setShowAnalysis] = useState(false);
  const [modelConfigId, setModelConfigId] = useState("");
  const [promptTemplateId, setPromptTemplateId] = useState("");
  const [promptVersionId, setPromptVersionId] = useState("");
  const [selectedAnalysisId, setSelectedAnalysisId] = useState("");
  const [selectedQuestionId, setSelectedQuestionId] = useState("");
  const [resolutionText, setResolutionText] = useState("");
  const [resolutionComment, setResolutionComment] = useState("");
  const [clarificationError, setClarificationError] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setProjectId("");
    setDocumentId("");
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
    const projects = projectsQuery.data?.data ?? [];
    if (!projectId || !projects.some((item) => item.id === projectId)) {
      setProjectId(projects[0]?.id ?? "");
    }
  }, [projectsQuery.data, projectId]);

  useEffect(() => {
    setDocumentId("");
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

  useEffect(() => {
    setShowAnalysis(false);
    setSelectedAnalysisId("");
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
  const availableModels = (analysisModelsQuery.data?.data ?? []).filter(
    (model) =>
      model.is_enabled &&
      activeProviders.some(
        (provider) => provider.id === model.provider_config_id,
      ),
  );
  const availablePrompts = (analysisPromptsQuery.data?.data ?? []).filter(
    (prompt) =>
      prompt.is_enabled && prompt.business_type === "requirement_analysis",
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

  const compatiblePromptVersions = useMemo(
    () =>
      (promptVersionsQuery.data?.data ?? []).filter(
        (version) => version.requirement_analysis_1_0_compatible,
      ),
    [promptVersionsQuery.data?.data],
  );

  useEffect(() => {
    if (
      !compatiblePromptVersions.some((version) => version.id === promptVersionId)
    ) {
      setPromptVersionId(compatiblePromptVersions[0]?.id ?? "");
    }
  }, [compatiblePromptVersions, promptVersionId]);

  const createAnalysisMutation = useMutation({
    mutationFn: () => {
      if (!selectedVersion || !modelConfigId || !promptVersionId) {
        throw new Error("请先选择可用的 AI 模型和需求分析 Prompt 版本。");
      }
      return createRequirementAnalysisTask(
        projectId,
        documentId,
        selectedVersion.id,
        {
          model_config_id: modelConfigId,
          prompt_version_id: promptVersionId,
          analysis_contract_version: "requirement-analysis-1.0",
          analysis_schema_version: "1.0",
        },
        createSecureIdempotencyKey(),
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

  const questionsQuery = useQuery({
    queryKey: [
      "requirement-analysis-questions",
      organizationId,
      projectId,
      selectedAnalysis?.id,
    ],
    queryFn: () => listRequirementQuestions(projectId, selectedAnalysis!.id),
    enabled:
      analysisWorkspaceEnabled && selectedAnalysis?.status === "succeeded",
  });

  const selectedQuestion: RequirementQuestion | undefined =
    questionsQuery.data?.data.find(
      (question) => question.id === selectedQuestionId,
    );

  const questionEventsQuery = useQuery({
    queryKey: [
      "requirement-question-events",
      organizationId,
      projectId,
      selectedAnalysis?.id,
      selectedQuestionId,
    ],
    queryFn: () =>
      listRequirementQuestionEvents(
        projectId,
        selectedAnalysis!.id,
        selectedQuestionId,
      ),
    enabled: Boolean(
      analysisWorkspaceEnabled &&
      selectedAnalysis?.status === "succeeded" &&
      selectedQuestionId,
    ),
  });

  useEffect(() => {
    setSelectedQuestionId("");
    setResolutionText("");
    setResolutionComment("");
    setClarificationError("");
  }, [selectedAnalysis?.id]);

  const clarificationMutation = useMutation({
    mutationFn: (action: RequirementResolutionEventInput["action"]) => {
      if (!selectedAnalysis || !selectedQuestion) {
        throw new Error("请先选择需要澄清的问题。");
      }
      if (
        (action === "resolved" || action === "revised") &&
        !resolutionText.trim()
      ) {
        throw new Error("请填写本次确认结论。");
      }
      return appendRequirementResolutionEvent(
        projectId,
        selectedAnalysis.id,
        selectedQuestion.id,
        {
          action,
          resolution_text: action === "reopened" ? null : resolutionText.trim(),
          comment: resolutionComment.trim() || null,
          expected_clarification_revision:
            selectedQuestion.clarification_revision,
        },
      );
    },
    onSuccess: async () => {
      setResolutionText("");
      setResolutionComment("");
      setClarificationError("");
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: [
            "requirement-analysis-questions",
            organizationId,
            projectId,
            selectedAnalysis?.id,
          ],
        }),
        queryClient.invalidateQueries({
          queryKey: [
            "requirement-analyses",
            organizationId,
            projectId,
            documentId,
          ],
        }),
        queryClient.invalidateQueries({
          queryKey: [
            "requirement-question-events",
            organizationId,
            projectId,
            selectedAnalysis?.id,
            selectedQuestionId,
          ],
        }),
      ]);
    },
    onError: async (error: unknown) => {
      if (error instanceof ApiError && error.status === 409) {
        setClarificationError(
          "问题状态或澄清修订号已被其他操作更新。已刷新最新状态，请核对事件历史后重新提交。",
        );
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: [
              "requirement-analysis-questions",
              organizationId,
              projectId,
              selectedAnalysis?.id,
            ],
          }),
          queryClient.invalidateQueries({
            queryKey: [
              "requirement-analyses",
              organizationId,
              projectId,
              documentId,
            ],
          }),
          queryClient.invalidateQueries({
            queryKey: [
              "requirement-question-events",
              organizationId,
              projectId,
              selectedAnalysis?.id,
              selectedQuestionId,
            ],
          }),
        ]);
        return;
      }
      setClarificationError(errorMessage(error));
    },
  });

  useEffect(() => {
    if (
      firstVersion &&
      !versions?.some((item) => item.id === selectedVersionId)
    ) {
      setSelectedVersionId(firstVersion.id);
    }
  }, [firstVersion, selectedVersionId, versions]);

  return (
    <section className="projects-page">
      <div className="page-heading">
        <div>
          <small>WORKSPACE / REQUIREMENTS</small>
          <h1>需求管理</h1>
          <p>按项目管理需求文档，并保留每次提交的不可覆盖版本。</p>
        </div>
        <button
          type="button"
          className="primary-button"
          disabled={!projectId}
          onClick={() => setShowCreate((value) => !value)}
        >
          {showCreate ? "取消创建" : "新建需求文档"}
        </button>
      </div>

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
        <div
          className="project-panel requirement-context-panel"
          role="group"
          aria-label="需求项目上下文"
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
        </div>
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
        <div
          className="project-panel requirement-document-context"
          role="group"
          aria-label="需求文档选择"
        >
          <label>
            需求文档
            <select
              aria-label="当前需求文档"
              value={documentId}
              onChange={(event) => setDocumentId(event.target.value)}
            >
              {documents.map((document) => (
                <option key={document.id} value={document.id}>
                  {document.title}
                </option>
              ))}
            </select>
          </label>
          {selectedDocument ? (
            <div className="project-summary">
              <div>
                <h2>{selectedDocument.title}</h2>
                <p>{selectedDocument.description || "暂无文档说明"}</p>
              </div>
              <RequirementStatus status={selectedDocument.status} />
            </div>
          ) : null}
        </div>
      ) : null}

      {selectedDocument ? (
        <div
          className="project-panel requirement-detail-panel"
          role="region"
          aria-label="需求文档版本与内容"
        >
          <div className="page-heading">
            <div>
              <h2>文档版本</h2>
              <p>每次提交都会生成新版本，历史内容不会被覆盖。</p>
            </div>
          </div>
          {versionsQuery.isPending ? <p role="status">正在加载版本…</p> : null}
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
              <div className="requirement-version-list" aria-label="版本历史">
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
                    <span className="project-status active">不可变历史</span>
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
                {createVersionMutation.isPending ? "正在保存…" : "保存为新版本"}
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
                      当前组织没有启用的需求分析 Prompt 模板，暂时不能发起分析。
                    </p>
                  ) : null}
                  {availableModels.length > 0 && availablePrompts.length > 0 ? (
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
                            !compatiblePromptVersions.length
                          }
                        >
                          {compatiblePromptVersions.map(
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
                      {!promptVersionsQuery.isPending &&
                      !promptVersionsQuery.isError &&
                      compatiblePromptVersions.length === 0 ? (
                        <p className="empty-state" role="status">
                          该模板没有符合冻结 Requirement Analysis 1.0 契约的 Prompt 版本。请注册标准 RA1 Prompt 后再发起分析；历史版本不会被用于执行。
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
                        !compatiblePromptVersions.some(
                          (version) => version.id === promptVersionId,
                        ) ||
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
                          <pre className="requirement-version-content">
                            {JSON.stringify(
                              selectedAnalysis.analysis_result,
                              null,
                              2,
                            )}
                          </pre>
                        ) : null}
                        {selectedAnalysis.status === "succeeded" ? (
                          <section
                            className="requirement-analysis-questions"
                            aria-label="需求澄清问题"
                          >
                            <h4>需求澄清问题</h4>
                            {questionsQuery.isPending ? (
                              <p role="status">正在加载澄清问题…</p>
                            ) : null}
                            {questionsQuery.isError ? (
                              <p className="form-error" role="alert">
                                {errorMessage(questionsQuery.error)}
                              </p>
                            ) : null}
                            {(questionsQuery.data?.data ?? []).map(
                              (question) => (
                                <article
                                  className="requirement-version-detail"
                                  key={question.id}
                                >
                                  <h5>
                                    {question.question_id} ·{" "}
                                    {question.question_text}
                                  </h5>
                                  <p>
                                    类型：{question.question_type ?? "未分类"}
                                    {" · "}
                                    影响：{question.impact ?? "未评估"}
                                    {" · "}
                                    状态：
                                    {question.current_status === "confirmed"
                                      ? "已确认"
                                      : "待澄清"}
                                  </p>
                                  {question.related_rule_ids.length > 0 ? (
                                    <p>
                                      关联规则：
                                      {question.related_rule_ids.join("、")}
                                    </p>
                                  ) : null}
                                  {question.source_text ? (
                                    <p>原文依据：{question.source_text}</p>
                                  ) : null}
                                  {question.suggested_resolution ? (
                                    <p>
                                      建议确认方向：
                                      {question.suggested_resolution}
                                    </p>
                                  ) : null}
                                  {question.latest_event ? (
                                    <p>
                                      最近操作：{question.latest_event.action}
                                      {" · "}
                                      {formatDate(
                                        question.latest_event.created_at,
                                      )}
                                    </p>
                                  ) : null}
                                  <button
                                    type="button"
                                    className="secondary-button"
                                    aria-pressed={
                                      selectedQuestionId === question.id
                                    }
                                    onClick={() => {
                                      setSelectedQuestionId(question.id);
                                      setClarificationError("");
                                    }}
                                  >
                                    {selectedQuestionId === question.id
                                      ? "正在查看澄清记录"
                                      : "查看澄清记录与操作"}
                                  </button>
                                </article>
                              ),
                            )}
                            {selectedQuestion ? (
                              <section
                                className="requirement-version-detail clarification-workspace"
                                aria-label={`${selectedQuestion.question_id} 澄清工作区`}
                              >
                                <h5>
                                  {selectedQuestion.question_id} · 澄清工作区
                                </h5>
                                <p>
                                  当前澄清修订号：
                                  {selectedQuestion.clarification_revision}
                                </p>
                                <h6>追加式事件历史</h6>
                                {questionEventsQuery.isPending ? (
                                  <p role="status">正在加载事件历史…</p>
                                ) : null}
                                {questionEventsQuery.isError ? (
                                  <p className="form-error" role="alert">
                                    {errorMessage(questionEventsQuery.error)}
                                  </p>
                                ) : null}
                                {(questionEventsQuery.data?.data ?? []).map(
                                  (event: RequirementResolutionEvent) => (
                                    <div
                                      className="requirement-clarification-event"
                                      key={event.id}
                                    >
                                      <p>
                                        修订 #{event.revision_no} ·{" "}
                                        {event.action === "resolved"
                                          ? "确认"
                                          : event.action === "revised"
                                            ? "修订"
                                            : "重新打开"}
                                        {" · "}
                                        {formatDate(event.created_at)}
                                      </p>
                                      {event.resolution_text ? (
                                        <p>结论：{event.resolution_text}</p>
                                      ) : null}
                                      {event.comment ? (
                                        <p>备注：{event.comment}</p>
                                      ) : null}
                                      <p>操作人：{event.actor_user_id}</p>
                                    </div>
                                  ),
                                )}
                                {!questionEventsQuery.isPending &&
                                !questionEventsQuery.isError &&
                                (questionEventsQuery.data?.data.length ?? 0) ===
                                  0 ? (
                                  <p className="empty-state">
                                    尚无澄清事件。确认后会在此保留完整历史。
                                  </p>
                                ) : null}
                                <label>
                                  {selectedQuestion.current_status ===
                                  "confirmed"
                                    ? "修订后的确认结论"
                                    : "确认结论"}
                                  <textarea
                                    rows={3}
                                    value={resolutionText}
                                    onChange={(event) =>
                                      setResolutionText(event.target.value)
                                    }
                                    placeholder="记录业务方确认的明确结论"
                                    disabled={clarificationMutation.isPending}
                                  />
                                </label>
                                <label>
                                  操作备注（选填）
                                  <textarea
                                    rows={2}
                                    value={resolutionComment}
                                    onChange={(event) =>
                                      setResolutionComment(event.target.value)
                                    }
                                    placeholder="补充本次澄清的背景或说明"
                                    disabled={clarificationMutation.isPending}
                                  />
                                </label>
                                {clarificationError ? (
                                  <p className="form-error" role="alert">
                                    {clarificationError}
                                  </p>
                                ) : null}
                                <div className="form-actions">
                                  {selectedQuestion.current_status ===
                                  "pending" ? (
                                    <button
                                      type="button"
                                      className="primary-button"
                                      disabled={
                                        clarificationMutation.isPending ||
                                        !resolutionText.trim()
                                      }
                                      onClick={() =>
                                        clarificationMutation.mutate("resolved")
                                      }
                                    >
                                      确认问题
                                    </button>
                                  ) : (
                                    <>
                                      <button
                                        type="button"
                                        className="primary-button"
                                        disabled={
                                          clarificationMutation.isPending ||
                                          !resolutionText.trim()
                                        }
                                        onClick={() =>
                                          clarificationMutation.mutate(
                                            "revised",
                                          )
                                        }
                                      >
                                        修订确认结论
                                      </button>
                                      <button
                                        type="button"
                                        className="secondary-button"
                                        disabled={
                                          clarificationMutation.isPending
                                        }
                                        onClick={() =>
                                          clarificationMutation.mutate(
                                            "reopened",
                                          )
                                        }
                                      >
                                        重新打开问题
                                      </button>
                                    </>
                                  )}
                                </div>
                              </section>
                            ) : null}
                            {!questionsQuery.isPending &&
                            !questionsQuery.isError &&
                            (questionsQuery.data?.data.length ?? 0) === 0 ? (
                              <p className="empty-state">
                                本次分析没有待澄清问题。
                              </p>
                            ) : null}
                          </section>
                        ) : null}
                        {selectedAnalysis.status === "failed" ? (
                          <p className="form-error">
                            本次分析未成功。请检查任务记录后重新发起分析。
                          </p>
                        ) : null}
                        <div className="requirement-version-hash">
                          <span>来源版本 SHA-256</span>
                          <code>{selectedAnalysis.source_content_sha256}</code>
                        </div>
                      </article>
                    ) : null}
                  </div>
                </>
              ) : null}
            </section>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
