import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import {
  getProjectTask,
  listProjectTaskAttempts,
  listProjectTaskEvents,
  listProjectTasks,
  type AITask,
  type AITaskStatus,
  type AITaskEvent,
} from "./taskApi";
import { subscribeTaskEventStream } from "./taskEventStream";

const PAGE_SIZE = 20;

const STATUS_LABELS: Record<AITaskStatus, string> = {
  queued: "排队中",
  running: "执行中",
  succeeded: "成功",
  partial: "部分成功",
  failed: "失败",
  cancel_requested: "正在取消",
  cancelled: "已取消",
};

function dateText(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat("zh-CN", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function errorText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403 || error.status === 404)
      return "当前账号无权访问该项目或任务，或资源已不存在。";
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function TaskStatus({ status }: { status: AITaskStatus }) {
  return (
    <span className={`task-status ${status}`}>{STATUS_LABELS[status]}</span>
  );
}

function TaskDetail({ projectId, task }: { projectId: string; task: AITask }) {
  const detailQuery = useQuery({
    queryKey: ["ai-task", projectId, task.id],
    queryFn: () => getProjectTask(projectId, task.id),
  });
  const attemptsQuery = useQuery({
    queryKey: ["ai-task-attempts", projectId, task.id],
    queryFn: () => listProjectTaskAttempts(projectId, task.id),
  });
  const eventsQuery = useQuery({
    queryKey: ["ai-task-events", projectId, task.id],
    queryFn: () => listProjectTaskEvents(projectId, task.id, 0, 100),
  });
  const detail = detailQuery.data?.data ?? task;
  const events = useMemo(
    () => eventsQuery.data?.data ?? [],
    [eventsQuery.data],
  );
  const attempts = attemptsQuery.data?.data ?? [];
  const queryClient = useQueryClient();

  useEffect(() => {
    if (
      !eventsQuery.isSuccess ||
      ["succeeded", "partial", "failed", "cancelled"].includes(detail.status)
    ) {
      return;
    }
    const initialCursor = events.reduce(
      (maximum, event) => Math.max(maximum, event.sequence_no),
      0,
    );
    const subscription = subscribeTaskEventStream(
      projectId,
      task.id,
      {
        onEvent: (event) => {
          queryClient.setQueryData(
            ["ai-task-events", projectId, task.id],
            (current: { data?: AITaskEvent[]; meta?: unknown } | undefined) => {
              const currentEvents = current?.data ?? [];
              if (
                currentEvents.some(
                  (item) => item.sequence_no === event.sequence_no,
                )
              ) {
                return current;
              }
              return {
                ...(current ?? {}),
                data: [...currentEvents, event].sort(
                  (left, right) => left.sequence_no - right.sequence_no,
                ),
              };
            },
          );
          void queryClient.invalidateQueries({
            queryKey: ["ai-task", projectId, task.id],
          });
          void queryClient.invalidateQueries({
            queryKey: ["ai-task-attempts", projectId, task.id],
          });
          void queryClient.invalidateQueries({ queryKey: ["ai-tasks"] });
        },
      },
      { afterSequence: initialCursor },
    );
    return () => subscription.close();
  }, [
    detail.status,
    events,
    eventsQuery.isSuccess,
    projectId,
    queryClient,
    task.id,
  ]);

  return (
    <section className="project-panel task-detail" aria-label="任务详情">
      <div className="detail-header">
        <div>
          <small>任务详情</small>
          <h2>{detail.task_type}</h2>
          <code>{detail.id}</code>
        </div>
        <TaskStatus status={detail.status} />
      </div>
      <dl className="task-metadata">
        <div>
          <dt>业务类型</dt>
          <dd>{detail.business_type || "—"}</dd>
        </div>
        <div>
          <dt>业务资源 ID</dt>
          <dd>{detail.business_id || "—"}</dd>
        </div>
        <div>
          <dt>创建时间</dt>
          <dd>{dateText(detail.created_at)}</dd>
        </div>
        <div>
          <dt>开始时间</dt>
          <dd>{dateText(detail.started_at)}</dd>
        </div>
        <div>
          <dt>完成时间</dt>
          <dd>{dateText(detail.finished_at)}</dd>
        </div>
        <div>
          <dt>执行进度</dt>
          <dd>
            {detail.progress.current}
            {detail.progress.total > 0 ? ` / ${detail.progress.total}` : ""}
          </dd>
        </div>
      </dl>
      {detail.error_message || detail.error?.message ? (
        <div className="task-error" role="alert">
          <strong>
            {detail.error_code || detail.error?.code || "任务执行失败"}
          </strong>
          <p>{detail.error_message || detail.error?.message}</p>
        </div>
      ) : null}
      <div className="task-event-heading">
        <h3>执行尝试</h3>
        <span>{attempts.length} 次</span>
      </div>
      {attemptsQuery.isPending ? <p role="status">正在加载执行尝试…</p> : null}
      {attemptsQuery.isError ? (
        <div className="error-state" role="alert">
          <p>{errorText(attemptsQuery.error)}</p>
          <button
            className="secondary-button"
            onClick={() => void attemptsQuery.refetch()}
          >
            重试
          </button>
        </div>
      ) : null}
      {attemptsQuery.isSuccess && attempts.length === 0 ? (
        <p className="empty-filter-state">该任务尚无 Worker 执行尝试记录。</p>
      ) : null}
      {attempts.length > 0 ? (
        <ol className="task-event-list">
          {attempts.map((attempt) => (
            <li key={attempt.id}>
              <div>
                <strong>
                  第 {attempt.attempt_no} 次 · {attempt.status}
                </strong>
                <small>
                  {dateText(attempt.started_at)} –{" "}
                  {dateText(attempt.finished_at)}
                </small>
              </div>
              {attempt.error_message ? (
                <p className="task-error">
                  {attempt.error_code || "执行失败"}：{attempt.error_message}
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
      <div className="task-event-heading">
        <h3>任务事件</h3>
        <span>{events.length} 条</span>
      </div>
      {eventsQuery.isPending ? <p role="status">正在加载事件历史…</p> : null}
      {eventsQuery.isError ? (
        <div className="error-state" role="alert">
          <p>{errorText(eventsQuery.error)}</p>
          <button
            className="secondary-button"
            onClick={() => void eventsQuery.refetch()}
          >
            重试
          </button>
        </div>
      ) : null}
      {eventsQuery.isSuccess && events.length === 0 ? (
        <p className="empty-filter-state">该任务暂无已记录事件。</p>
      ) : null}
      {events.length > 0 ? (
        <ol className="task-event-list">
          {events.map((event) => (
            <li key={event.id}>
              <div>
                <strong>{event.event_type}</strong>
                <small>
                  #{event.sequence_no} · {dateText(event.created_at)}
                </small>
              </div>
              <pre>{JSON.stringify(event.payload, null, 2)}</pre>
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}

export function TaskCenterPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const [projectChoice, setProjectChoice] = useState("");
  const [statusChoice, setStatusChoice] = useState<"all" | AITaskStatus>("all");
  const [page, setPage] = useState(1);
  const [selectedTaskId, setSelectedTaskId] = useState("");

  useEffect(() => {
    setProjectChoice("");
    setStatusChoice("all");
    setPage(1);
    setSelectedTaskId("");
  }, [organizationId]);

  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, "task-center"],
    queryFn: () => listProjects(organizationId!, 1, 100),
    enabled: Boolean(organizationId),
  });
  const projects = useMemo(
    () => projectsQuery.data?.data ?? [],
    [projectsQuery.data],
  );
  const projectId =
    projects.find((project) => project.id === projectChoice)?.id ??
    projects[0]?.id ??
    "";

  useEffect(() => {
    if (
      projectChoice &&
      !projects.some((project) => project.id === projectChoice)
    )
      setProjectChoice("");
  }, [projectChoice, projects]);

  useEffect(() => {
    setPage(1);
    setSelectedTaskId("");
  }, [projectId, statusChoice]);

  const tasksQuery = useQuery({
    queryKey: ["ai-tasks", organizationId, projectId, page, statusChoice],
    queryFn: () =>
      listProjectTasks(
        projectId,
        page,
        PAGE_SIZE,
        statusChoice === "all" ? undefined : statusChoice,
      ),
    enabled: Boolean(organizationId && projectId),
  });
  const allTasks = tasksQuery.data?.data ?? [];
  const tasks = allTasks;
  const selectedTask =
    tasks.find((task) => task.id === selectedTaskId) ?? tasks[0];
  const total = tasksQuery.data?.meta.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  useEffect(() => {
    if (selectedTaskId && !tasks.some((task) => task.id === selectedTaskId))
      setSelectedTaskId("");
  }, [selectedTaskId, tasks]);

  return (
    <section className="task-center-page">
      <div className="page-heading">
        <div>
          <small>WORKSPACE / AI TASKS</small>
          <h1>AI 任务中心</h1>
          <p>查看项目内 AI 任务的执行状态、错误信息与持久化事件记录。</p>
        </div>
      </div>

      {!organizationId ? (
        <div className="project-panel empty-state">
          <h2>尚未选择组织</h2>
          <p>请先在页面顶部选择一个组织，再查看 AI 任务。</p>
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
          <p>{errorText(projectsQuery.error)}</p>
          <button
            className="secondary-button"
            onClick={() => void projectsQuery.refetch()}
          >
            重试
          </button>
        </div>
      ) : null}
      {organizationId && projectsQuery.isSuccess && projects.length === 0 ? (
        <div className="project-panel empty-state">
          <h2>当前组织还没有项目</h2>
          <p>创建项目后，项目中的 AI 任务会显示在这里。</p>
        </div>
      ) : null}

      {projectId ? (
        <>
          <div className="project-panel task-toolbar">
            <label>
              项目
              <select
                aria-label="任务所属项目"
                value={projectId}
                onChange={(event) => setProjectChoice(event.target.value)}
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}（{project.key}）
                  </option>
                ))}
              </select>
            </label>
            <label>
              任务状态
              <select
                aria-label="任务状态筛选"
                value={statusChoice}
                onChange={(event) =>
                  setStatusChoice(event.target.value as "all" | AITaskStatus)
                }
              >
                <option value="all">全部状态</option>
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {tasksQuery.isPending ? (
            <div className="project-panel" role="status">
              正在加载任务…
            </div>
          ) : null}
          {tasksQuery.isError ? (
            <div className="project-panel error-state" role="alert">
              <h2>任务加载失败</h2>
              <p>{errorText(tasksQuery.error)}</p>
              <button
                className="secondary-button"
                onClick={() => void tasksQuery.refetch()}
              >
                重试
              </button>
            </div>
          ) : null}
          {tasksQuery.isSuccess && allTasks.length === 0 ? (
            <div className="project-panel empty-state">
              <h2>当前项目暂无 AI 任务</h2>
              <p>需求分析、测试点或测试用例等异步任务创建后，会出现在这里。</p>
            </div>
          ) : null}
          {tasksQuery.isSuccess && allTasks.length > 0 ? (
            <>
              <div className="task-center-layout">
                <section
                  className="project-panel task-list-panel"
                  aria-label="任务列表"
                >
                  <div className="task-list-heading">
                    <h2>任务列表</h2>
                    <span>筛选结果共 {total} 条</span>
                  </div>
                  {tasks.length === 0 ? (
                    <p className="empty-filter-state">
                      没有符合当前筛选条件的任务。
                    </p>
                  ) : null}
                  <div className="task-list">
                    {tasks.map((task) => (
                      <button
                        type="button"
                        className={`task-list-item ${selectedTask?.id === task.id ? "selected" : ""}`}
                        key={task.id}
                        onClick={() => setSelectedTaskId(task.id)}
                      >
                        <span className="task-list-item-top">
                          <strong>{task.task_type}</strong>
                          <TaskStatus status={task.status} />
                        </span>
                        <small>{dateText(task.created_at)}</small>
                        <code>{task.id}</code>
                      </button>
                    ))}
                  </div>
                  <div className="pagination">
                    <span>
                      第 {page} / {pageCount} 页
                    </span>
                    <div>
                      <button
                        className="secondary-button"
                        disabled={page <= 1}
                        onClick={() => setPage((value) => value - 1)}
                      >
                        上一页
                      </button>
                      <button
                        className="secondary-button"
                        disabled={page >= pageCount}
                        onClick={() => setPage((value) => value + 1)}
                      >
                        下一页
                      </button>
                    </div>
                  </div>
                </section>
                {selectedTask ? (
                  <TaskDetail projectId={projectId} task={selectedTask} />
                ) : (
                  <section className="project-panel empty-state">
                    <h2>没有匹配的任务</h2>
                    <p>请调整状态筛选条件。</p>
                  </section>
                )}
              </div>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
