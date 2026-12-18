import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import {
  appendRequirementResolutionEvent,
  createTestPointGenerationBatch,
  getRequirementGenerationReadiness,
  listRequirementQuestions,
  listRequirementResolutionEvents,
  type RequirementAnalysis,
  type RequirementQuestion,
  type RequirementResolutionAction,
  type RequirementResolutionEvent,
} from "./requirementApi";

type Props = {
  projectId: string;
  analysis: RequirementAnalysis;
};

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403) return "当前账号没有确认需求或生成测试点的权限。";
    if (error.status === 404) return "需求分析或问题记录不存在，请刷新页面。";
    if (error.status === 409)
      return error.message || "需求确认状态已变化，请刷新后重试。";
    if (error.status === 422)
      return error.message || "提交内容不符合要求，请检查输入。";
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function actionLabel(action: RequirementResolutionAction): string {
  if (action === "resolved") return "确认";
  if (action === "revised") return "修订";
  return "重新打开";
}

async function refreshClarificationQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  projectId: string,
  analysisId: string,
) {
  await Promise.all([
    queryClient.invalidateQueries({
      queryKey: ["requirement-questions", projectId, analysisId],
    }),
    queryClient.invalidateQueries({
      queryKey: ["requirement-resolution-events", projectId, analysisId],
    }),
    queryClient.invalidateQueries({
      queryKey: ["requirement-generation-readiness", projectId, analysisId],
    }),
    queryClient.invalidateQueries({ queryKey: ["requirement-analyses"] }),
  ]);
}

type QuestionCardProps = {
  projectId: string;
  analysisId: string;
  clarificationRevision: number | undefined;
  question: RequirementQuestion;
};

function RequirementQuestionCard({
  projectId,
  analysisId,
  clarificationRevision,
  question,
}: QuestionCardProps) {
  const queryClient = useQueryClient();
  const [action, setAction] = useState<RequirementResolutionAction>(
    question.current_status === "confirmed" ? "revised" : "resolved",
  );
  const [resolutionText, setResolutionText] = useState(
    question.latest_event?.resolution_text ?? "",
  );
  const [comment, setComment] = useState("");
  const [showHistory, setShowHistory] = useState(false);

  useEffect(() => {
    setAction(question.current_status === "confirmed" ? "revised" : "resolved");
    setResolutionText(question.latest_event?.resolution_text ?? "");
    setComment("");
  }, [question.id, question.current_status, question.latest_event?.id]);

  const eventsQuery = useQuery({
    queryKey: [
      "requirement-resolution-events",
      projectId,
      analysisId,
      question.id,
    ],
    queryFn: () =>
      listRequirementResolutionEvents(projectId, analysisId, question.id),
    enabled: showHistory,
  });

  const mutation = useMutation({
    mutationFn: () => {
      if (clarificationRevision === undefined) {
        throw new Error("正在读取最新确认修订，请稍后重试。");
      }
      return appendRequirementResolutionEvent(
        projectId,
        analysisId,
        question.id,
        {
          action,
          resolution_text: action === "reopened" ? null : resolutionText.trim(),
          comment: comment.trim() || null,
          expected_clarification_revision: clarificationRevision,
        },
      );
    },
    onSuccess: async () => {
      await refreshClarificationQueries(queryClient, projectId, analysisId);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        await refreshClarificationQueries(queryClient, projectId, analysisId);
      }
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    mutation.mutate();
  }

  const resolutionRequired = action !== "reopened";
  const canSubmit =
    clarificationRevision !== undefined &&
    !mutation.isPending &&
    (!resolutionRequired || Boolean(resolutionText.trim()));

  return (
    <article className="requirement-question-card">
      <div className="requirement-question-heading">
        <h4>
          问题 {question.question_no}：{question.question_text}
        </h4>
        <span className={`clarification-status ${question.current_status}`}>
          {question.current_status === "confirmed" ? "已确认" : "待确认"}
        </span>
      </div>
      <p className="requirement-question-module">
        所属模块：{question.module_name}
      </p>
      {question.source_text ? (
        <div className="requirement-question-source">
          <strong>来源原文</strong>
          <p>{question.source_text}</p>
        </div>
      ) : null}
      {question.latest_event?.resolution_text ? (
        <div className="requirement-question-latest">
          <strong>
            最新处理说明 · {actionLabel(question.latest_event.action)}
          </strong>
          <p>{question.latest_event.resolution_text}</p>
        </div>
      ) : null}
      <form className="requirement-clarification-form" onSubmit={submit}>
        <label>
          确认操作
          <select
            aria-label="确认操作"
            value={action}
            onChange={(event) =>
              setAction(event.target.value as RequirementResolutionAction)
            }
          >
            <option value="resolved">确认</option>
            <option value="revised">修订</option>
            <option value="reopened">重新打开</option>
          </select>
        </label>
        <label>
          确认说明
          <textarea
            aria-label="确认说明"
            value={resolutionText}
            onChange={(event) => setResolutionText(event.target.value)}
            placeholder={
              action === "reopened"
                ? "重新打开时可留空；也可以补充重新确认的原因。"
                : "填写明确的业务规则、边界或修订后的结论。"
            }
          />
        </label>
        <label>
          备注（选填）
          <textarea
            aria-label="确认备注"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder="记录确认来源或补充说明。"
          />
        </label>
        {mutation.isError ? (
          <p className="form-error" role="alert">
            {mutation.error instanceof ApiError && mutation.error.status === 409
              ? "确认记录已被其他人更新。页面已刷新最新状态，请核对后重新提交。"
              : errorMessage(mutation.error)}
          </p>
        ) : null}
        {mutation.isSuccess ? (
          <p className="status" role="status">
            确认事件已保存，并已重新读取服务端状态。
          </p>
        ) : null}
        <div className="clarification-form-actions">
          <button
            className="primary-button"
            type="submit"
            disabled={!canSubmit}
          >
            {mutation.isPending ? "正在保存…" : "提交确认记录"}
          </button>
        </div>
      </form>
      <button
        className="clarification-history-toggle"
        type="button"
        aria-expanded={showHistory}
        onClick={() => setShowHistory((value) => !value)}
      >
        {showHistory ? "隐藏确认历史" : "查看确认历史"}
      </button>
      {showHistory ? (
        <div>
          {eventsQuery.isPending ? (
            <p role="status">正在加载确认历史…</p>
          ) : null}
          {eventsQuery.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(eventsQuery.error)}
            </p>
          ) : null}
          {eventsQuery.data?.data.length ? (
            <ol className="clarification-event-history">
              {eventsQuery.data.data.map(
                (event: RequirementResolutionEvent) => (
                  <li key={event.id}>
                    <strong>
                      修订 {event.revision_no} · {actionLabel(event.action)}
                    </strong>
                    <span> · 所属模块：{event.module_name}</span>
                    <span>
                      {" "}
                      · {new Date(event.created_at).toLocaleString()}
                    </span>
                    {event.resolution_text ? (
                      <p>{event.resolution_text}</p>
                    ) : null}
                    {event.comment ? <p>备注：{event.comment}</p> : null}
                  </li>
                ),
              )}
            </ol>
          ) : null}
          {eventsQuery.isSuccess && eventsQuery.data.data.length === 0 ? (
            <p className="empty-state">尚无确认记录。</p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export function RequirementClarificationWorkspace({
  projectId,
  analysis,
}: Props) {
  const queryClient = useQueryClient();
  const [generationTask, setGenerationTask] = useState<{
    taskId: string;
    batchId: string;
  } | null>(null);

  const questionsQuery = useQuery({
    queryKey: ["requirement-questions", projectId, analysis.id],
    queryFn: () => listRequirementQuestions(projectId, analysis.id),
    enabled: analysis.status === "succeeded",
  });
  const readinessQuery = useQuery({
    queryKey: ["requirement-generation-readiness", projectId, analysis.id],
    queryFn: () => getRequirementGenerationReadiness(projectId, analysis.id),
    enabled: analysis.status === "succeeded",
  });

  const generationMutation = useMutation({
    mutationFn: () => {
      const readiness = readinessQuery.data?.data;
      if (!readiness?.can_generate_test_points) {
        throw new Error("当前需求分析尚未满足测试点生成条件。");
      }
      if (!globalThis.crypto?.randomUUID) {
        throw new Error(
          "当前浏览器不支持安全的幂等请求标识，请升级浏览器后重试。",
        );
      }
      return createTestPointGenerationBatch(
        projectId,
        analysis.id,
        {
          generation_profile: "default",
          options: {},
          expected_clarification_revision: readiness.clarification_revision,
        },
        globalThis.crypto.randomUUID(),
      );
    },
    onSuccess: (response) => {
      setGenerationTask({
        taskId: response.data.task_id,
        batchId: response.data.resource_id,
      });
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        await refreshClarificationQueries(queryClient, projectId, analysis.id);
      }
    },
  });

  if (analysis.status !== "succeeded") return null;

  const questions = questionsQuery.data?.data ?? [];
  const readiness = readinessQuery.data?.data;
  const canGenerate =
    readiness?.can_generate_test_points === true &&
    !questionsQuery.isPending &&
    !questionsQuery.isError &&
    !readinessQuery.isPending &&
    !readinessQuery.isError;

  return (
    <section
      className="requirement-clarification-workspace"
      aria-labelledby="requirement-clarification-heading"
    >
      <div className="requirement-clarification-heading">
        <h3 id="requirement-clarification-heading">需求确认工作区</h3>
        <p>
          逐项确认分析提出的问题。确认记录由服务端持久化；测试点生成是否放行以服务端
          readiness 和 P0 Gate 为准。
        </p>
      </div>
      <div className="requirement-question-list">
        {questionsQuery.isPending ? (
          <p role="status">正在加载待确认问题…</p>
        ) : null}
        {questionsQuery.isError ? (
          <p className="form-error" role="alert">
            {errorMessage(questionsQuery.error)}
          </p>
        ) : null}
        {questions.map((question) => (
          <RequirementQuestionCard
            key={question.id}
            projectId={projectId}
            analysisId={analysis.id}
            clarificationRevision={readiness?.clarification_revision}
            question={question}
          />
        ))}
        {questionsQuery.isSuccess && questions.length === 0 ? (
          <p className="empty-state">本次分析没有待确认问题。</p>
        ) : null}
      </div>
      <section
        className="requirement-readiness-panel"
        aria-label="测试点生成准入状态"
      >
        <h4>测试点生成准入</h4>
        {readinessQuery.isPending ? (
          <p role="status">正在检查生成条件…</p>
        ) : null}
        {readinessQuery.isError ? (
          <p className="form-error" role="alert">
            {errorMessage(readinessQuery.error)}
          </p>
        ) : null}
        {readiness ? (
          <>
            <p>
              {readiness.can_generate_test_points
                ? "当前需求分析已满足测试点生成条件。"
                : "存在未满足的需求确认条件，暂不可生成测试点。"}
            </p>
            {readiness.blockers.length ? (
              <ul className="requirement-readiness-blockers">
                {readiness.blockers.map((blocker) => {
                  const blockedNumbers = (blocker.question_ids ?? [])
                    .map((id) =>
                      questions.find((question) => question.id === id),
                    )
                    .filter((question) => question !== undefined)
                    .map((question) => question.question_no);
                  return (
                    <li key={blocker.code}>
                      {blocker.message}
                      {blockedNumbers.length
                        ? `（问题 ${blockedNumbers.join("、")}）`
                        : ""}
                    </li>
                  );
                })}
              </ul>
            ) : null}
            <p>当前确认修订：{readiness.clarification_revision}</p>
          </>
        ) : null}
        {generationMutation.isError ? (
          <p className="form-error" role="alert">
            {generationMutation.error instanceof ApiError &&
            generationMutation.error.status === 409
              ? "需求确认状态已变化。页面已刷新准入状态，请核对后重新发起生成。"
              : errorMessage(generationMutation.error)}
          </p>
        ) : null}
        {generationTask ? (
          <div className="requirement-generation-result" role="status">
            <strong>测试点生成任务已创建</strong>
            <span>任务 ID</span>
            <code>{generationTask.taskId}</code>
            <span>批次 ID</span>
            <code>{generationTask.batchId}</code>
          </div>
        ) : null}
        <div className="form-actions">
          <button
            className="primary-button"
            type="button"
            disabled={!canGenerate || generationMutation.isPending}
            onClick={() => generationMutation.mutate()}
          >
            {generationMutation.isPending
              ? "正在创建生成任务…"
              : "开始生成测试点"}
          </button>
        </div>
      </section>
    </section>
  );
}
