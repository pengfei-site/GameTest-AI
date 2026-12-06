import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import {
  createProject,
  deleteProject,
  getProject,
  listProjects,
  updateProject,
  type Project,
} from "./projectApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403) return "当前账号没有执行此操作的权限。";
    if (error.status === 404) return "项目不存在，或你没有访问权限。";
    if (error.status === 409) {
      return error.message || "项目 Key 已在当前组织中使用。";
    }
    if (error.status === 422) {
      return error.message || "提交内容不符合要求，请检查输入。";
    }
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function ProjectStatus({ status }: { status: Project["status"] }) {
  return (
    <span className={`project-status ${status}`}>
      {status === "active" ? "进行中" : "已归档"}
    </span>
  );
}

export function ProjectsPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [description, setDescription] = useState("");
  useEffect(() => {
    setPage(1);
    setShowCreate(false);
    setName("");
    setKey("");
    setDescription("");
  }, [organizationId]);
  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, page],
    queryFn: () => listProjects(organizationId!, page, 20),
    enabled: Boolean(organizationId),
  });
  const createMutation = useMutation({
    mutationFn: () =>
      createProject(organizationId!, {
        name: name.trim(),
        key: key.trim().toUpperCase(),
        description: description.trim() || null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["projects", organizationId],
      });
      setPage(1);
      setName("");
      setKey("");
      setDescription("");
      setShowCreate(false);
    },
  });

  function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createMutation.mutate();
  }

  const total = projectsQuery.data?.meta.total ?? 0;
  const pageSize = projectsQuery.data?.meta.page_size ?? 20;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));

  return (
    <section className="projects-page">
      <div className="page-heading">
        <div>
          <small>WORKSPACE / PROJECTS</small>
          <h1>项目管理</h1>
          <p>管理当前组织下的项目及其生命周期。</p>
        </div>
        <button
          type="button"
          className="primary-button"
          disabled={!organizationId}
          onClick={() => setShowCreate((value) => !value)}
        >
          {showCreate ? "取消创建" : "新建项目"}
        </button>
      </div>

      {!organizationId ? (
        <div className="project-panel empty-state">
          <h2>尚未选择组织</h2>
          <p>请先在页面顶部选择一个组织，再查看或创建项目。</p>
        </div>
      ) : null}

      {showCreate && organizationId ? (
        <form className="project-panel project-form" onSubmit={submitCreate}>
          <h2>创建项目</h2>
          <label>
            项目名称
            <input
              required
              minLength={1}
              maxLength={160}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：移动端重构"
            />
          </label>
          <label>
            项目 Key
            <input
              required
              minLength={2}
              maxLength={32}
              pattern="[A-Za-z0-9_-]{2,32}"
              value={key}
              onChange={(event) => setKey(event.target.value.toUpperCase())}
              placeholder="例如：MOBILE_V2"
            />
            <small>
              2–32
              位，仅允许英文字母、数字、下划线和连字符；保存时统一转为大写。
            </small>
          </label>
          <label>
            项目描述
            <textarea
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="简要说明项目目标（选填）"
            />
          </label>
          {createMutation.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(createMutation.error)}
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
              disabled={
                createMutation.isPending ||
                !name.trim() ||
                !/^[A-Z0-9_-]{2,32}$/.test(key.trim().toUpperCase())
              }
            >
              {createMutation.isPending ? "正在创建…" : "创建项目"}
            </button>
          </div>
        </form>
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
      projectsQuery.isSuccess &&
      projectsQuery.data.data.length === 0 ? (
        <div className="project-panel empty-state">
          <h2>当前组织还没有项目</h2>
          <p>创建第一个项目，开始组织需求与测试工作。</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => setShowCreate(true)}
          >
            创建第一个项目
          </button>
        </div>
      ) : null}
      {organizationId && projectsQuery.data?.data.length ? (
        <>
          <div className="project-list">
            {projectsQuery.data.data.map((project) => (
              <Link
                className="project-card"
                to={`/projects/${project.id}`}
                key={project.id}
              >
                <div className="project-card-top">
                  <span className="project-key">{project.key}</span>
                  <ProjectStatus status={project.status} />
                </div>
                <h2>{project.name}</h2>
                <p>{project.description || "暂无项目描述"}</p>
                <small>
                  创建于 {new Date(project.created_at).toLocaleDateString()}
                </small>
              </Link>
            ))}
          </div>
          <div className="pagination">
            <span>
              共 {total} 个项目 · 第 {page} / {pageCount} 页
            </span>
            <div>
              <button
                type="button"
                className="secondary-button"
                disabled={page <= 1}
                onClick={() => setPage((value) => value - 1)}
              >
                上一页
              </button>
              <button
                type="button"
                className="secondary-button"
                disabled={page >= pageCount}
                onClick={() => setPage((value) => value + 1)}
              >
                下一页
              </button>
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}

export function ProjectDetailPage() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrganizationId = useAuthStore(
    (state) => state.activeOrganizationId,
  );
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const projectQuery = useQuery({
    queryKey: ["project", activeOrganizationId, projectId],
    queryFn: () => getProject(projectId),
    enabled: Boolean(projectId && activeOrganizationId),
  });
  const updateMutation = useMutation({
    mutationFn: (input: {
      name?: string;
      description?: string | null;
      status?: "active" | "archived";
    }) => updateProject(projectId, input),
    onSuccess: async (response) => {
      queryClient.setQueryData(
        ["project", activeOrganizationId, projectId],
        response,
      );
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      setEditing(false);
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () => deleteProject(projectId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate("/projects", { replace: true });
    },
  });
  const project = projectQuery.data?.data;

  function beginEdit() {
    if (!project) return;
    setName(project.name);
    setDescription(project.description ?? "");
    setEditing(true);
  }

  if (!activeOrganizationId) {
    return (
      <div className="project-panel empty-state">
        <h2>尚未选择组织</h2>
        <p>请先选择组织，再查看项目详情。</p>
        <Link to="/projects">返回项目列表</Link>
      </div>
    );
  }
  if (projectQuery.isPending) {
    return (
      <div className="project-panel" role="status">
        正在加载项目详情…
      </div>
    );
  }
  if (projectQuery.isError) {
    return (
      <div className="project-panel error-state" role="alert">
        <h1>无法加载项目</h1>
        <p>{errorMessage(projectQuery.error)}</p>
        <Link to="/projects">返回项目列表</Link>
      </div>
    );
  }
  if (!project) return null;

  return (
    <section className="projects-page">
      <Link className="back-link" to="/projects">
        ← 返回项目列表
      </Link>
      <div className="page-heading">
        <div>
          <small>PROJECT / {project.key}</small>
          <h1>{project.name}</h1>
          <p>{project.description || "暂无项目描述"}</p>
        </div>
        <ProjectStatus status={project.status} />
      </div>

      <div className="project-panel detail-panel">
        <div className="detail-header">
          <h2>项目概览</h2>
          <div className="form-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={beginEdit}
            >
              编辑项目
            </button>
            {project.status === "active" ? (
              <button
                type="button"
                className="secondary-button"
                disabled={updateMutation.isPending}
                onClick={() => updateMutation.mutate({ status: "archived" })}
              >
                归档项目
              </button>
            ) : (
              <button
                type="button"
                className="secondary-button"
                disabled={updateMutation.isPending}
                onClick={() => updateMutation.mutate({ status: "active" })}
              >
                恢复项目
              </button>
            )}
            <button
              type="button"
              className="danger-button"
              onClick={() => {
                if (
                  window.confirm(
                    `确定软删除项目“${project.name}”吗？该项目将从项目列表中隐藏。`,
                  )
                ) {
                  deleteMutation.mutate();
                }
              }}
            >
              删除项目
            </button>
          </div>
        </div>
        {editing ? (
          <form
            className="project-form"
            onSubmit={(event) => {
              event.preventDefault();
              updateMutation.mutate({
                name: name.trim(),
                description: description.trim(),
              });
            }}
          >
            <label>
              项目名称
              <input
                required
                minLength={1}
                maxLength={160}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <label>
              项目描述
              <textarea
                rows={4}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setEditing(false)}
              >
                取消
              </button>
              <button
                type="submit"
                className="primary-button"
                disabled={updateMutation.isPending || !name.trim()}
              >
                保存修改
              </button>
            </div>
          </form>
        ) : (
          <dl className="project-metadata">
            <div>
              <dt>项目 Key</dt>
              <dd>{project.key}</dd>
            </div>
            <div>
              <dt>项目状态</dt>
              <dd>
                <ProjectStatus status={project.status} />
              </dd>
            </div>
            <div>
              <dt>创建时间</dt>
              <dd>{new Date(project.created_at).toLocaleString()}</dd>
            </div>
            <div>
              <dt>最近更新</dt>
              <dd>{new Date(project.updated_at).toLocaleString()}</dd>
            </div>
            <div>
              <dt>项目 ID</dt>
              <dd className="mono">{project.id}</dd>
            </div>
          </dl>
        )}
        {updateMutation.isError ? (
          <p className="form-error" role="alert">
            {errorMessage(updateMutation.error)}
          </p>
        ) : null}
        {deleteMutation.isError ? (
          <p className="form-error" role="alert">
            {errorMessage(deleteMutation.error)}
          </p>
        ) : null}
        {deleteMutation.isPending ? <p role="status">正在删除项目…</p> : null}
      </div>
      <div className="project-panel upcoming-panel">
        <h2>项目工作区</h2>
        <p>
          需求文档管理将在后续 Slice
          中开放。当前切片仅交付项目基础信息与生命周期管理。
        </p>
      </div>
    </section>
  );
}
