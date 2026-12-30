import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BusinessPageHeader,
  BusinessPageToolbar,
  BusinessSplitLayout,
} from "./BusinessPageLayout";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import {
  cancelProjectTask,
  getProjectTask,
  listProjectTaskAttempts,
  listAllProjectTaskEvents,
  listProjectTasks,
  mergeTaskEvents,
  recoverProjectTaskEvents,
  type AITask,
  type AITaskStatus,
  type AITaskEvent,
} from "./taskApi";
import { subscribeTaskEventStream } from "./taskEventStream";
import {
  createRequirementAnalysisTask,
  createTestPointGenerationBatch,
  getRequirementAnalysis,
} from "./requirementApi";
import { getTestPointBatch } from "./testPointApi";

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

const STATUS_MESSAGES: Record<AITaskStatus, string> = {
  queued: "任务已创建，正在等待 Worker 调度。",
  running: "Worker 正在执行任务。",
  succeeded: "任务已成功完成。",
  partial: "任务已结束，结果为部分成功；请查看执行记录与业务资源。",
  failed: "任务执行失败；请查看错误信息和 Attempt 历史。",
  cancel_requested: "取消请求已提交，等待 Worker 安全停止。",
  cancelled: "任务已取消。",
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

function relaunchErrorText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录后再发起。";
    if (error.status === 403) return "当前账号没有重新发起该业务任务的权限。";
    if (error.status === 404)
      return "原业务资源已不存在或当前账号无权访问，未创建新任务。";
    if (error.status === 409) {
      return "来源分析或澄清确认状态已变化，或仍有未确认问题。新任务未创建，请刷新需求中心并检查后重试。";
    }
    if (error.status === 422) {
      return `当前模型、Prompt 配置或来源条件不可用：${error.message}`;
    }
    if (error.status === 429) return "请求过于频繁，请稍后再试。";
    if (error.status >= 500)
      return "服务暂时不可用，原任务未被修改；可以安全重试。";
  }
  if (error instanceof TypeError) {
    return "网络连接中断，尚未确认新任务是否创建；再次点击会复用同一幂等请求标识，避免重复创建。";
  }
  return error instanceof Error ? error.message : "重新发起失败，请稍后重试。";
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
    retry: (failureCount, error) => {
      const fatalClientError =
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500 &&
        error.status !== 408 &&
        error.status !== 429;
      return !fatalClientError && failureCount < 2;
    },
  });
  const attemptsQuery = useQuery({
    queryKey: ["ai-task-attempts", projectId, task.id],
    queryFn: () => listProjectTaskAttempts(projectId, task.id),
  });
  const eventsQuery = useQuery({
    queryKey: ["ai-task-events", projectId, task.id],
    queryFn: () => listAllProjectTaskEvents(projectId, task.id),
  });
  const detail = detailQuery.data?.data ?? task;
  const events = useMemo(
    () => eventsQuery.data?.data ?? [],
    [eventsQuery.data],
  );
  const attempts = attemptsQuery.data?.data ?? [];
  const queryClient = useQueryClient();
  const initialCursorRef = useRef(0);
  const [streamMessage, setStreamMessage] = useState<string | null>(null);
  const [eventSyncMessage, setEventSyncMessage] = useState<string | null>(null);
  const [relaunchMessage, setRelaunchMessage] = useState<string | null>(null);
  const relaunchIdempotencyKeyRef = useRef<string | null>(null);

  const invalidateTaskSnapshot = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: ["ai-task", projectId, task.id],
    });
    void queryClient.invalidateQueries({
      queryKey: ["ai-task-attempts", projectId, task.id],
    });
    void queryClient.invalidateQueries({ queryKey: ["ai-tasks"] });
  }, [projectId, queryClient, task.id]);

  const cancelMutation = useMutation({
    mutationFn: () => cancelProjectTask(projectId, task.id),
    onSuccess: (response) => {
      queryClient.setQueryData(["ai-task", projectId, task.id], response);
      queryClient.setQueriesData(
        { queryKey: ["ai-tasks"] },
        (current: { data?: AITask[]; meta?: unknown } | undefined) => {
          if (!current?.data) return current;
          return {
            ...current,
            data: current.data.map((item) =>
              item.id === task.id ? response.data : item,
            ),
          };
        },
      );
      void queryClient.invalidateQueries({
        queryKey: ["ai-task-attempts", projectId, task.id],
      });
      void queryClient.invalidateQueries({ queryKey: ["ai-tasks"] });
      void queryClient.invalidateQueries({
        queryKey: ["ai-task-events", projectId, task.id],
      });
    },
    onError: () => {
      // A 409 can mean the Worker reached a new state while the user clicked cancel.
      // Always reconcile from the server instead of guessing the resulting status.
      invalidateTaskSnapshot();
      void queryClient.invalidateQueries({
        queryKey: ["ai-task-events", projectId, task.id],
      });
    },
  });

  const relaunchMutation = useMutation({
    mutationFn: async () => {
      if (!detail.result_resource || !detail.relaunch) {
        throw new Error("当前任务没有可重新发起的真实业务资源。");
      }
      if (!["failed", "partial", "cancelled"].includes(detail.status)) {
        throw new Error("只有失败、部分成功或已取消的终态任务可以重新发起。");
      }
      if (!globalThis.crypto?.randomUUID) {
        throw new Error(
          "当前浏览器不支持安全的幂等请求标识，请升级浏览器后重试。",
        );
      }
      const idempotencyKey =
        relaunchIdempotencyKeyRef.current ?? globalThis.crypto.randomUUID();
      relaunchIdempotencyKeyRef.current = idempotencyKey;

      if (
        detail.relaunch.type === "requirement_analysis" &&
        detail.result_resource.type === "requirement_analysis"
      ) {
        if (!detail.model_config_id || !detail.prompt_version_id) {
          throw new Error(
            "原需求分析任务缺少模型或 Prompt 配置，无法安全重新发起。",
          );
        }
        const analysisResponse = await getRequirementAnalysis(
          projectId,
          detail.result_resource.id,
        );
        const analysis = analysisResponse.data;
        if (
          analysis.id !== detail.result_resource.id ||
          !analysis.requirement_document_id
        ) {
          throw new Error("需求分析资源与原任务不匹配，已停止重新发起。");
        }
        const created = await createRequirementAnalysisTask(
          projectId,
          analysis.requirement_document_id,
          analysis.document_version_id,
          {
            model_config_id: detail.model_config_id,
            prompt_version_id: detail.prompt_version_id,
            analysis_schema_version: analysis.analysis_schema_version,
          },
          idempotencyKey,
        );
        return created.data.task.id;
      }

      if (
        detail.relaunch.type === "test_point_generation" &&
        detail.result_resource.type === "test_point_generation_batch"
      ) {
        const batchResponse = await getTestPointBatch(
          projectId,
          detail.result_resource.id,
        );
        const batch = batchResponse.data;
        if (batch.id !== detail.result_resource.id) {
          throw new Error("测试点生成批次与原任务不匹配，已停止重新发起。");
        }
        const analysisResponse = await getRequirementAnalysis(
          projectId,
          batch.analysis_id,
        );
        const created = await createTestPointGenerationBatch(
          projectId,
          batch.analysis_id,
          {
            expected_clarification_revision:
              analysisResponse.data.clarification_revision,
            generation_profile: detail.relaunch.generation_profile,
            options: detail.relaunch.options,
          },
          idempotencyKey,
        );
        return created.data.task_id;
      }

      throw new Error("任务类型与业务资源类型不匹配，已停止重新发起。");
    },
    onSuccess: async (newTaskId) => {
      relaunchIdempotencyKeyRef.current = null;
      setRelaunchMessage(
        `已创建新任务 ${newTaskId}。原任务、Attempt 和事件历史均保持不变。`,
      );
      await queryClient.invalidateQueries({ queryKey: ["ai-tasks"] });
    },
  });

  useEffect(() => {
    initialCursorRef.current = events.reduce(
      (maximum, event) => Math.max(maximum, event.sequence_no),
      0,
    );
  }, [events]);

  useEffect(() => {
    if (
      !eventsQuery.isSuccess ||
      ["succeeded", "partial", "failed", "cancelled"].includes(detail.status)
    ) {
      return;
    }
    const eventKey = ["ai-task-events", projectId, task.id];
    const subscription = subscribeTaskEventStream(
      projectId,
      task.id,
      {
        onConnected: () => {
          setStreamMessage(null);
          // REST is authoritative for task / Attempt snapshots after every
          // initial connection and reconnect; SSE replays events after cursor.
          invalidateTaskSnapshot();
        },
        onError: (error) => {
          const fatal =
            error instanceof ApiError &&
            error.status >= 400 &&
            error.status < 500 &&
            error.status !== 408 &&
            error.status !== 429;
          setStreamMessage(
            fatal
              ? "实时事件连接失败，请检查登录状态和项目访问权限。"
              : "实时事件连接暂时中断，正在重连；任务状态会通过 REST 快照重新同步。",
          );
          invalidateTaskSnapshot();
        },
        onEvent: async (event) => {
          setStreamMessage(null);
          const cached = queryClient.getQueryData<{
            data?: AITaskEvent[];
            meta?: unknown;
          }>(eventKey);
          const currentEvents = cached?.data ?? [];
          const currentCursor = currentEvents.reduce(
            (maximum, item) => Math.max(maximum, item.sequence_no),
            0,
          );
          const appendEvents = (incoming: AITaskEvent[]) => {
            queryClient.setQueryData(
              eventKey,
              (
                current: { data?: AITaskEvent[]; meta?: unknown } | undefined,
              ) => ({
                ...(current ?? {}),
                data: mergeTaskEvents(current?.data ?? [], incoming),
              }),
            );
          };

          if (event.sequence_no > currentCursor + 1) {
            const recovered = await recoverProjectTaskEvents(
              projectId,
              task.id,
              currentCursor,
              event.sequence_no,
            );
            const recoveredCursor = recovered.reduce(
              (maximum, item) => Math.max(maximum, item.sequence_no),
              currentCursor,
            );
            if (recoveredCursor < event.sequence_no - 1) {
              setEventSyncMessage(
                "检测到事件序号缺口，持久化历史暂未返回全部缺失事件；正在从原游标重试。",
              );
              throw new Error(
                "Task event history recovery returned an incomplete sequence.",
              );
            }
            appendEvents([...recovered, event]);
          } else {
            appendEvents([event]);
          }
          setEventSyncMessage(null);
          invalidateTaskSnapshot();
        },
      },
      { afterSequence: initialCursorRef.current },
    );
    return () => subscription.close();
  }, [
    detail.status,
    eventsQuery.isSuccess,
    invalidateTaskSnapshot,
    projectId,
    queryClient,
    task.id,
  ]);

  const cancelError =
    cancelMutation.error instanceof ApiError &&
    cancelMutation.error.status === 409
      ? "任务状态已变化，已重新读取服务端状态。"
      : cancelMutation.error
        ? errorText(cancelMutation.error)
        : null;

  return (
    <section className="project-panel task-detail" aria-label="任务详情">
      <div className="detail-header">
        <div>
          <small>任务详情</small>
          <h2>{detail.task_type}</h2>
          <code>{detail.id}</code>
        </div>
        <div className="task-detail-actions">
          <TaskStatus status={detail.status} />
          {detailQuery.isSuccess &&
          detail.result_resource &&
          detail.relaunch &&
          ["failed", "partial", "cancelled"].includes(detail.status) ? (
            <button
              type="button"
              className="secondary-button"
              disabled={relaunchMutation.isPending}
              onClick={() => {
                setRelaunchMessage(null);
                relaunchMutation.mutate();
              }}
            >
              {relaunchMutation.isPending ? "正在创建新任务…" : "重新发起任务"}
            </button>
          ) : null}
          {detail.status === "queued" || detail.status === "running" ? (
            <button
              type="button"
              className="secondary-button"
              disabled={cancelMutation.isPending}
              onClick={() => cancelMutation.mutate()}
            >
              {cancelMutation.isPending ? "正在提交…" : "取消任务"}
            </button>
          ) : null}
        </div>
      </div>
      <p className="task-state-message" role="status">
        {STATUS_MESSAGES[detail.status]}
      </p>
      {detailQuery.isError ? (
        <div className="error-state" role="alert">
          <p>{errorText(detailQuery.error)}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void detailQuery.refetch()}
          >
            重试加载任务详情
          </button>
        </div>
      ) : null}
      {detail.status === "cancel_requested" ? (
        <p className="task-stream-message" role="status">
          取消请求已提交，正在等待 Worker
          安全停止；任务最终状态以服务端确认为准。
        </p>
      ) : null}
      {streamMessage ? (
        <p className="task-stream-message" role="status">
          {streamMessage}
        </p>
      ) : null}
      {eventSyncMessage ? (
        <p className="task-stream-message" role="status">
          {eventSyncMessage}
        </p>
      ) : null}
      {relaunchMessage ? (
        <p className="task-stream-message" role="status">
          {relaunchMessage}
        </p>
      ) : null}
      {relaunchMutation.error ? (
        <div className="task-error" role="alert">
          重新发起失败：{relaunchErrorText(relaunchMutation.error)}
        </div>
      ) : null}
      {cancelError ? (
        <div className="task-error" role="alert">
          {cancelError}
        </div>
      ) : null}
      <dl className="task-metadata">
        <div>
          <dt>业务类型</dt>
          <dd>{detail.business_type || "—"}</dd>
        </div>
        <div>
          <dt>关联业务资源 ID</dt>
          <dd>{detail.business_id || "—"}</dd>
        </div>
        {detail.result_resource ? (
          <div>
            <dt>结果资源</dt>
            <dd>
              <Link to={detail.result_resource.href}>
                {detail.result_resource.type === "requirement_analysis"
                  ? "打开需求分析记录"
                  : detail.result_resource.type ===
                      "test_point_generation_batch"
                    ? "打开测试点生成批次"
                    : "打开测试用例生成批次"}
                {" · "}
                {detail.result_resource.id}
              </Link>
            </dd>
          </div>
        ) : null}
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
  const [searchParams] = useSearchParams();
  const requestedProjectId = searchParams.get("projectId") ?? "";
  const [projectChoice, setProjectChoice] = useState(requestedProjectId);
  const [statusChoice, setStatusChoice] = useState<"all" | AITaskStatus>("all");
  const [page, setPage] = useState(1);
  const [selectedTaskId, setSelectedTaskId] = useState("");

  useEffect(() => {
    setProjectChoice(requestedProjectId);
    setStatusChoice("all");
    setPage(1);
    setSelectedTaskId("");
  }, [organizationId, requestedProjectId]);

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
    if (!projectsQuery.isSuccess) return;
    if (
      projectChoice &&
      !projects.some((project) => project.id === projectChoice)
    )
      setProjectChoice("");
  }, [projectChoice, projects, projectsQuery.isSuccess]);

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
    <section className="task-center-page business-page-layout">
      <BusinessPageHeader
        eyebrow="WORKSPACE / AI TASKS"
        title="AI 任务中心"
        description="查看项目内 AI 任务的执行状态、错误信息与持久化事件记录。"
      />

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
          <BusinessPageToolbar
            label="任务筛选"
            className="project-panel task-toolbar"
          >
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
          </BusinessPageToolbar>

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
              <BusinessSplitLayout
                className="task-center-layout"
                label="AI 任务列表与详情"
              >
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
              </BusinessSplitLayout>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
