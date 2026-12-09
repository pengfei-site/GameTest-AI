import {
  useEffect,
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
  type RequirementDocument,
} from "./requirementApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "登录状态已失效，请重新登录。";
    }
    if (error.status === 403) {
      return "当前账号没有管理此项目需求的权限。";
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
  const [projectId, setProjectId] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [versionText, setVersionText] = useState("");
  const [filename, setFilename] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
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
        </div>
      ) : null}
    </section>
  );
}
