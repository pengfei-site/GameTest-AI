import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  BusinessPageHeader,
  BusinessPageToolbar,
  BusinessSplitLayout,
} from "./BusinessPageLayout";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useSearchParams } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import {
  getTestPointSourceContext,
  listBatchTestPoints,
  listTestPointBatches,
  listTestPointVersions,
  updateTestPoint,
  type TestPoint,
  type TestPointContent,
} from "./testPointApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403 || error.status === 404) {
      return "当前账号无权访问该测试点，或资源已不存在。";
    }
    if (error.status === 409) {
      return "测试点版本已发生变化，已刷新当前数据，请检查后重新提交。";
    }
    if (error.status === 422)
      return error.message || "内容未通过服务端校验，请检查字段和需求来源。";
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function validationOf(
  batch: { result_summary: Record<string, unknown> } | undefined,
) {
  const value = batch?.result_summary.validation;
  return value && typeof value === "object"
    ? (value as Record<string, unknown>)
    : null;
}

function initialDraft(point: TestPoint | undefined): TestPointContent | null {
  return point ? { ...point.content } : null;
}

export function TestPointCenterPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const [projectChoice, setProjectChoice] = useState(
    () => searchParams.get("projectId") ?? "",
  );
  const [batchChoice, setBatchChoice] = useState(
    () => searchParams.get("batchId") ?? "",
  );
  const [pointChoice, setPointChoice] = useState("");
  const [pointSearch, setPointSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [draft, setDraft] = useState<TestPointContent | null>(null);
  const [changeSummary, setChangeSummary] = useState("");
  const [showEditor, setShowEditor] = useState(false);
  const [editConflict, setEditConflict] = useState(false);
  const preserveDraftOnConflict = useRef(false);
  const [selectedVersionNo, setSelectedVersionNo] = useState<number | null>(
    null,
  );

  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, "test-point-center"],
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
    ) {
      setProjectChoice("");
    }
  }, [projectChoice, projects]);

  const batchesQuery = useQuery({
    queryKey: ["test-point-batches", projectId],
    queryFn: () => listTestPointBatches(projectId),
    enabled: Boolean(projectId),
  });
  const batches = useMemo(
    () => batchesQuery.data?.data ?? [],
    [batchesQuery.data],
  );
  const batchId =
    batches.find((batch) => batch.id === batchChoice)?.id ??
    batches[0]?.id ??
    "";

  useEffect(() => {
    if (!batchesQuery.isSuccess) return;
    if (batchChoice && !batches.some((batch) => batch.id === batchChoice)) {
      setBatchChoice("");
    }
  }, [batchChoice, batches]);

  const pointsQuery = useQuery({
    queryKey: ["test-points", projectId, batchId],
    queryFn: () => listBatchTestPoints(projectId, batchId),
    enabled: Boolean(projectId && batchId),
  });
  const points = useMemo(
    () => pointsQuery.data?.data ?? [],
    [pointsQuery.data],
  );
  const visiblePoints = useMemo(() => {
    const query = pointSearch.trim().toLocaleLowerCase();
    return points.filter((item) => {
      const matchesQuery =
        !query ||
        [
          item.point_key,
          item.content.point_id,
          item.content.title,
          item.module_name,
          item.module_key,
          item.content.requirement_id,
          item.content.test_objective,
        ].some((value) => value.toLocaleLowerCase().includes(query));
      return (
        matchesQuery &&
        (!categoryFilter || item.content.category === categoryFilter) &&
        (!priorityFilter || item.content.priority === priorityFilter)
      );
    });
  }, [points, pointSearch, categoryFilter, priorityFilter]);
  const point =
    visiblePoints.find((item) => item.id === pointChoice) ?? visiblePoints[0];

  useEffect(() => {
    if (pointChoice && !visiblePoints.some((item) => item.id === pointChoice)) {
      setPointChoice(visiblePoints[0]?.id ?? "");
    }
  }, [pointChoice, visiblePoints]);

  const sourceQuery = useQuery({
    queryKey: ["test-point-source-context", projectId, batchId],
    queryFn: () => getTestPointSourceContext(projectId, batchId),
    enabled: Boolean(projectId && batchId),
  });
  const versionsQuery = useQuery({
    queryKey: ["test-point-versions", projectId, point?.id],
    queryFn: () => listTestPointVersions(projectId, point!.id),
    enabled: Boolean(projectId && point?.id),
  });
  const versions = versionsQuery.data?.data ?? [];
  const displayedVersion =
    selectedVersionNo === null
      ? null
      : (versions.find((version) => version.version_no === selectedVersionNo) ??
        null);

  useEffect(() => {
    if (preserveDraftOnConflict.current) {
      preserveDraftOnConflict.current = false;
      return;
    }
    setDraft(initialDraft(point));
    setChangeSummary("");
    setShowEditor(false);
    setEditConflict(false);
    setSelectedVersionNo(null);
  }, [point]);

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!point || !draft) throw new Error("当前没有可编辑的测试点");
      return updateTestPoint(projectId, point.id, {
        expected_version_no: point.current_version_no,
        content: draft,
        change_summary: changeSummary.trim() || null,
      });
    },
    onSuccess: async (response) => {
      queryClient.setQueryData(
        ["test-points", projectId, batchId],
        (previous: { data: TestPoint[]; meta: unknown } | undefined) =>
          previous
            ? {
                ...previous,
                data: previous.data.map((item) =>
                  item.id === response.data.id ? response.data : item,
                ),
              }
            : previous,
      );
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["test-point-versions", projectId, response.data.id],
        }),
        queryClient.invalidateQueries({
          queryKey: ["test-point-batches", projectId],
        }),
      ]);
      setDraft({ ...response.data.content });
      setChangeSummary("");
      setShowEditor(false);
      setEditConflict(false);
      preserveDraftOnConflict.current = false;
      setSelectedVersionNo(null);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        preserveDraftOnConflict.current = true;
        setEditConflict(true);
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: ["test-points", projectId, batchId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["test-point-versions", projectId, point?.id],
          }),
        ]);
      }
    },
  });

  function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    updateMutation.mutate();
  }

  const validation = validationOf(batches.find((item) => item.id === batchId));
  const sourceContext = sourceQuery.data?.data;
  const sourceRule = useMemo(
    () =>
      sourceContext?.business_rules.find(
        (rule) => rule.rule_id === point?.content.requirement_id,
      ),
    [sourceContext, point],
  );
  return (
    <section className="test-point-page business-page-layout">
      <BusinessPageHeader
        eyebrow="TEST ASSETS / TEST POINTS"
        title="测试点中心"
        description="查看生成批次、需求规则来源、质量诊断与版本历史；支持经过服务端校验的版本化编辑。"
      />

      {!organizationId ? (
        <div className="project-panel empty-state">
          <h2>尚未选择组织</h2>
          <p>请先在页面顶部选择组织，再进入测试点中心。</p>
        </div>
      ) : null}
      {organizationId && projectsQuery.isPending ? (
        <div className="project-panel" role="status">
          正在加载项目…
        </div>
      ) : null}
      {projectsQuery.isError ? (
        <div className="project-panel error-state" role="alert">
          <h2>项目加载失败</h2>
          <p>{errorMessage(projectsQuery.error)}</p>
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
          <p>先创建项目并完成需求分析、测试点生成，再到这里管理测试点。</p>
        </div>
      ) : null}

      {projectId ? (
        <>
          <BusinessPageToolbar
            label="测试点工作区筛选"
            className="project-panel test-point-toolbar"
          >
            <label>
              当前项目
              <select
                aria-label="当前项目"
                value={projectId}
                onChange={(event) => {
                  setProjectChoice(event.target.value);
                  setBatchChoice("");
                  setPointChoice("");
                }}
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.key} · {project.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              生成批次
              <select
                aria-label="生成批次"
                value={batchId}
                onChange={(event) => {
                  setBatchChoice(event.target.value);
                  setPointChoice("");
                }}
              >
                {batches.map((batch) => (
                  <option key={batch.id} value={batch.id}>
                    Batch #{batch.batch_no} · {batch.status} ·{" "}
                    {new Date(batch.created_at).toLocaleString()}
                  </option>
                ))}
              </select>
            </label>
          </BusinessPageToolbar>

          {batchesQuery.isPending ? (
            <div className="project-panel" role="status">
              正在加载生成批次…
            </div>
          ) : null}
          {batchesQuery.isError ? (
            <div className="project-panel error-state" role="alert">
              <h2>批次加载失败</h2>
              <p>{errorMessage(batchesQuery.error)}</p>
              <button
                className="secondary-button"
                onClick={() => void batchesQuery.refetch()}
              >
                重试
              </button>
            </div>
          ) : null}
          {batchesQuery.isSuccess && batches.length === 0 ? (
            <div className="project-panel empty-state">
              <h2>当前项目还没有测试点生成批次</h2>
              <p>
                请先在需求中心完成需求分析和测试点生成；生成成功后，批次及资产会出现在这里。
              </p>
            </div>
          ) : null}

          {batchId ? (
            <>
              <section
                className="project-panel source-context-panel"
                aria-label="批次与来源诊断"
              >
                <div className="detail-header">
                  <div>
                    <h2>批次来源与上下文</h2>
                    <p>
                      以下信息来自生成批次冻结的输入快照，不会随当前需求文档变化。
                    </p>
                  </div>
                  {sourceQuery.isError ? (
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => void sourceQuery.refetch()}
                    >
                      重试加载来源
                    </button>
                  ) : null}
                </div>
                {sourceQuery.isPending ? (
                  <p role="status">正在加载冻结来源上下文…</p>
                ) : null}
                {sourceQuery.isError ? (
                  <p className="form-error" role="alert">
                    来源上下文加载失败：{errorMessage(sourceQuery.error)}
                  </p>
                ) : null}
                {sourceContext ? (
                  <>
                    <div className="test-point-content-grid">
                      <div>
                        <small>需求分析 ID</small>
                        <p>{sourceContext.analysis_id}</p>
                      </div>
                      <div>
                        <small>需求文档 / 版本</small>
                        <p>
                          {sourceContext.document_id} /{" "}
                          {sourceContext.document_version_id}
                        </p>
                      </div>
                      <div>
                        <small>澄清修订号</small>
                        <p>Revision {sourceContext.clarification_revision}</p>
                      </div>
                      <div>
                        <small>上下文结构版本</small>
                        <p>{sourceContext.context_schema_version}</p>
                      </div>
                      <div>
                        <small>需求版本 SHA-256</small>
                        <p>
                          {sourceContext.document_version_sha256 ?? "未记录"}
                        </p>
                      </div>
                      <div>
                        <small>冻结上下文 SHA-256</small>
                        <p>{sourceContext.context_sha256}</p>
                      </div>
                    </div>
                    <details>
                      <summary>
                        冻结模块快照（{sourceContext.modules.length}）
                      </summary>
                      {sourceContext.modules.length ? (
                        <ul>
                          {sourceContext.modules.map((module) => (
                            <li key={module.module_id}>
                              <strong>{module.module_name}</strong>
                              <small>
                                {" "}
                                · {module.module_key}
                                {module.is_other ? " · OTHER" : ""}
                              </small>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p>该批次冻结上下文未记录模块快照。</p>
                      )}
                    </details>
                    <details>
                      <summary>
                        已确认需求问题（
                        {sourceContext.resolved_questions.length}）
                      </summary>
                      {sourceContext.resolved_questions.length ? (
                        <ul>
                          {sourceContext.resolved_questions.map((question) => (
                            <li key={question.question_id}>
                              <strong>
                                {question.question_key ?? question.question_id}
                              </strong>
                              <p>{question.question_text}</p>
                              <p>确认结论：{question.resolution_text}</p>
                              <small>
                                修订号 {question.resolution_revision} · 事件{" "}
                                {question.resolution_event_id}
                              </small>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p>该批次没有关联已确认问题。</p>
                      )}
                    </details>
                  </>
                ) : null}
              </section>

              <div className="test-point-summary-grid">
                <article className="project-panel">
                  <small>批次状态</small>
                  <strong>
                    {batches.find((item) => item.id === batchId)?.status}
                  </strong>
                  <span>
                    Batch #
                    {batches.find((item) => item.id === batchId)?.batch_no}
                  </span>
                </article>
                <article className="project-panel">
                  <small>来源确认版本</small>
                  <strong>
                    Revision {sourceContext?.clarification_revision ?? "—"}
                  </strong>
                  <span>
                    {sourceQuery.isError
                      ? "来源上下文加载失败"
                      : sourceQuery.isPending
                        ? "来源上下文加载中…"
                        : `上下文 SHA-256：${sourceContext?.context_sha256?.slice(0, 12) ?? "—"}`}
                  </span>
                </article>
                <article className="project-panel">
                  <small>测试点数量</small>
                  <strong>{points.length}</strong>
                  <span>当前批次 active 资产</span>
                </article>
              </div>

              {validation ? (
                <section
                  className="project-panel validation-panel"
                  aria-label="Python Validator 诊断"
                >
                  <div>
                    <h2>Python Validator 诊断</h2>
                    <span
                      className={
                        validation.result === "failed"
                          ? "validation-failed"
                          : "validation-passed"
                      }
                    >
                      {String(validation.result ?? "未知")}
                    </span>
                  </div>
                  <p>
                    Validator {String(validation.validator_name ?? "—")} · v
                    {String(validation.validator_version ?? "—")}·{" "}
                    {String(validation.total ?? 0)} 条 · 错误{" "}
                    {String(validation.error_count ?? 0)} · 警告{" "}
                    {String(validation.warning_count ?? 0)}
                  </p>
                  {Array.isArray(validation.warnings) &&
                  validation.warnings.length > 0 ? (
                    <ul>
                      {validation.warnings.map((warning, index) => (
                        <li key={index}>
                          {typeof warning === "object" &&
                          warning !== null &&
                          "message" in warning
                            ? String(warning.message)
                            : JSON.stringify(warning)}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p>当前批次没有记录 Validator 警告。</p>
                  )}
                  {Array.isArray(validation.parameterized_candidates) &&
                  validation.parameterized_candidates.length > 0 ? (
                    <details>
                      <summary>
                        参数化候选（{validation.parameterized_candidates.length}
                        ）
                      </summary>
                      <pre>
                        {JSON.stringify(
                          validation.parameterized_candidates,
                          null,
                          2,
                        )}
                      </pre>
                    </details>
                  ) : null}
                </section>
              ) : null}

              {pointsQuery.isPending ? (
                <div className="project-panel" role="status">
                  正在加载测试点…
                </div>
              ) : null}
              {pointsQuery.isError ? (
                <div className="project-panel error-state" role="alert">
                  <h2>测试点加载失败</h2>
                  <p>{errorMessage(pointsQuery.error)}</p>
                  <button
                    className="secondary-button"
                    onClick={() => void pointsQuery.refetch()}
                  >
                    重试
                  </button>
                </div>
              ) : null}
              {pointsQuery.isSuccess && points.length === 0 ? (
                <div className="project-panel empty-state">
                  <h2>该批次没有可用测试点</h2>
                  <p>批次可能失败、取消，或没有生成可保存的资产。</p>
                </div>
              ) : null}

              {points.length > 0 ? (
                <BusinessSplitLayout
                  className="test-point-workspace"
                  label="测试点列表与详情"
                >
                  <aside className="project-panel test-point-list">
                    <h2>测试点列表</h2>
                    <label>
                      搜索测试点
                      <input
                        aria-label="搜索测试点"
                        type="search"
                        value={pointSearch}
                        onChange={(event) => setPointSearch(event.target.value)}
                        placeholder="编号、标题、模块、需求规则…"
                      />
                    </label>
                    <div className="editor-fields">
                      <label>
                        测试类别
                        <select
                          aria-label="按测试类别筛选"
                          value={categoryFilter}
                          onChange={(event) =>
                            setCategoryFilter(event.target.value)
                          }
                        >
                          <option value="">全部类别</option>
                          <option value="positive">正向</option>
                          <option value="negative">负向</option>
                          <option value="boundary">边界</option>
                          <option value="exception">异常</option>
                          <option value="state">状态</option>
                          <option value="data">数据</option>
                        </select>
                      </label>
                      <label>
                        优先级
                        <select
                          aria-label="按优先级筛选"
                          value={priorityFilter}
                          onChange={(event) =>
                            setPriorityFilter(event.target.value)
                          }
                        >
                          <option value="">全部优先级</option>
                          <option value="P0">P0</option>
                          <option value="P1">P1</option>
                          <option value="P2">P2</option>
                          <option value="P3">P3</option>
                        </select>
                      </label>
                    </div>
                    <div className="list-filter-summary" aria-live="polite">
                      显示 {visiblePoints.length} / {points.length} 个测试点
                      {pointSearch || categoryFilter || priorityFilter ? (
                        <button
                          type="button"
                          className="text-button"
                          onClick={() => {
                            setPointSearch("");
                            setCategoryFilter("");
                            setPriorityFilter("");
                          }}
                        >
                          清除筛选
                        </button>
                      ) : null}
                    </div>
                    {visiblePoints.length === 0 ? (
                      <p className="empty-filter-state">
                        没有符合当前搜索和筛选条件的测试点，请调整条件或清除筛选。
                      </p>
                    ) : null}
                    {visiblePoints.map((item) => (
                      <button
                        type="button"
                        key={item.id}
                        className={
                          item.id === point?.id
                            ? "test-point-list-item selected"
                            : "test-point-list-item"
                        }
                        onClick={() => setPointChoice(item.id)}
                      >
                        <span>
                          {item.point_key} · v{item.current_version_no}
                        </span>
                        <strong>{item.content.title}</strong>
                        <small>
                          {item.module_name}
                          {item.is_other ? " · OTHER" : ""} ·{" "}
                          {item.content.category} · {item.content.priority}
                        </small>
                      </button>
                    ))}
                  </aside>

                  {point ? (
                    <div className="test-point-detail-column">
                      <section className="project-panel test-point-detail">
                        <div className="detail-header">
                          <div>
                            <small>
                              {point.point_key} / {point.content.point_id}
                            </small>
                            <h2>{point.content.title}</h2>
                            <p>
                              所属模块：{point.module_name}
                              {point.is_other ? "（OTHER）" : ""} · 当前版本 v
                              {point.current_version_no} ·{" "}
                              {point.content.category} ·{" "}
                              {point.content.priority}
                            </p>
                          </div>
                          <div className="form-actions">
                            <button
                              className="secondary-button"
                              onClick={() => {
                                setSelectedVersionNo(null);
                                setDraft({ ...point.content });
                                setChangeSummary("");
                                setEditConflict(false);
                                updateMutation.reset();
                                setShowEditor((value) => !value);
                              }}
                            >
                              {showEditor ? "取消编辑" : "编辑测试点"}
                            </button>
                          </div>
                        </div>

                        <div className="test-point-content-grid">
                          <div>
                            <small>所属模块</small>
                            <p>
                              {point.module_name}（{point.module_key}）
                            </p>
                          </div>
                          <div>
                            <small>测试目标</small>
                            <p>{point.content.test_objective}</p>
                          </div>
                          <div>
                            <small>覆盖描述</small>
                            <p>{point.content.coverage_description}</p>
                          </div>
                          <div>
                            <small>需求规则 ID</small>
                            <p>{point.content.requirement_id}</p>
                          </div>
                          <div>
                            <small>权威来源规则</small>
                            <p>
                              {sourceRule?.rule_text ??
                                point.content.source_rule}
                            </p>
                          </div>
                        </div>
                        {!sourceQuery.isPending &&
                        sourceQuery.isSuccess &&
                        !sourceRule ? (
                          <p className="form-error" role="status">
                            冻结来源中未找到需求规则{" "}
                            {point.content.requirement_id}
                            。当前内容保留原始来源文本；保存仍以服务端校验结果为准。
                          </p>
                        ) : null}
                        {sourceRule &&
                        sourceRule.rule_text !== point.content.source_rule ? (
                          <p className="form-error">
                            当前内容与批次冻结来源规则不一致。服务端会阻止保存，请检查来源链路。
                          </p>
                        ) : null}

                        {showEditor && draft ? (
                          <form
                            className="test-point-editor"
                            onSubmit={submitEdit}
                          >
                            {editConflict ? (
                              <div className="form-error" role="alert">
                                <strong>
                                  检测到并发修改，服务器当前版本已刷新为 v
                                  {point.current_version_no}
                                </strong>
                                <p>服务器最新标题：{point.content.title}</p>
                                <p>
                                  你的编辑草稿仍被保留。请比较服务器最新内容与草稿，再决定如何处理。
                                </p>
                                <div className="form-actions">
                                  <button
                                    type="button"
                                    className="secondary-button"
                                    onClick={() => {
                                      setDraft({ ...point.content });
                                      setChangeSummary("");
                                      setEditConflict(false);
                                      updateMutation.reset();
                                    }}
                                  >
                                    放弃草稿并载入最新版本
                                  </button>
                                  <button
                                    type="button"
                                    className="primary-button"
                                    onClick={() => {
                                      setEditConflict(false);
                                      updateMutation.reset();
                                    }}
                                  >
                                    保留草稿并基于最新版本重试
                                  </button>
                                </div>
                              </div>
                            ) : null}
                            <h3>编辑测试点 · 保存后生成新版本</h3>
                            <label>
                              测试点标题
                              <input
                                required
                                maxLength={300}
                                value={draft.title}
                                onChange={(event) =>
                                  setDraft({
                                    ...draft,
                                    title: event.target.value,
                                  })
                                }
                              />
                            </label>
                            <label>
                              测试目标
                              <textarea
                                required
                                rows={3}
                                value={draft.test_objective}
                                onChange={(event) =>
                                  setDraft({
                                    ...draft,
                                    test_objective: event.target.value,
                                  })
                                }
                              />
                            </label>
                            <label>
                              覆盖描述
                              <textarea
                                required
                                rows={4}
                                value={draft.coverage_description}
                                onChange={(event) =>
                                  setDraft({
                                    ...draft,
                                    coverage_description: event.target.value,
                                  })
                                }
                              />
                            </label>
                            <div className="editor-fields">
                              <label>
                                测试类别
                                <select
                                  value={draft.category}
                                  onChange={(event) =>
                                    setDraft({
                                      ...draft,
                                      category: event.target
                                        .value as TestPointContent["category"],
                                    })
                                  }
                                >
                                  <option value="positive">正向</option>
                                  <option value="negative">负向</option>
                                  <option value="boundary">边界</option>
                                  <option value="exception">异常</option>
                                  <option value="state">状态</option>
                                  <option value="data">数据</option>
                                </select>
                              </label>
                              <label>
                                优先级
                                <select
                                  value={draft.priority}
                                  onChange={(event) =>
                                    setDraft({
                                      ...draft,
                                      priority: event.target
                                        .value as TestPointContent["priority"],
                                    })
                                  }
                                >
                                  <option value="P0">P0</option>
                                  <option value="P1">P1</option>
                                  <option value="P2">P2</option>
                                  <option value="P3">P3</option>
                                </select>
                              </label>
                            </div>
                            <div className="readonly-source">
                              <span>不可编辑标识：{draft.point_id}</span>
                              <span>
                                所属模块：{point.module_name}（只读，不可修改）
                              </span>
                              <span>
                                需求规则 ID / 原文由冻结来源上下文校验
                              </span>
                            </div>
                            <label>
                              修改说明
                              <input
                                maxLength={500}
                                value={changeSummary}
                                onChange={(event) =>
                                  setChangeSummary(event.target.value)
                                }
                                placeholder="说明本次修改原因（选填）"
                              />
                            </label>
                            {updateMutation.isError && !editConflict ? (
                              <p className="form-error" role="alert">
                                {errorMessage(updateMutation.error)}
                              </p>
                            ) : null}
                            <div className="form-actions">
                              <button
                                type="button"
                                className="secondary-button"
                                onClick={() => {
                                  setDraft({ ...point.content });
                                  setChangeSummary("");
                                  setShowEditor(false);
                                }}
                              >
                                放弃修改
                              </button>
                              <button
                                type="submit"
                                className="primary-button"
                                disabled={updateMutation.isPending}
                              >
                                {updateMutation.isPending
                                  ? "正在校验并保存…"
                                  : "保存为新版本"}
                              </button>
                            </div>
                            <p className="editor-hint">
                              保存时服务端会校验完整批次的测试点结构、point_id
                              唯一性和需求规则原文；校验失败不会创建版本。
                            </p>
                          </form>
                        ) : null}
                      </section>

                      <section className="project-panel version-panel">
                        <div className="detail-header">
                          <div>
                            <h2>版本历史</h2>
                            <p>每次成功编辑都会追加不可变版本。</p>
                          </div>
                        </div>
                        {versionsQuery.isPending ? (
                          <p role="status">正在加载版本历史…</p>
                        ) : null}
                        {versionsQuery.isError ? (
                          <div className="form-error" role="alert">
                            <p>
                              版本历史加载失败：
                              {errorMessage(versionsQuery.error)}
                            </p>
                            <button
                              type="button"
                              className="secondary-button"
                              onClick={() => void versionsQuery.refetch()}
                            >
                              重试加载版本历史
                            </button>
                          </div>
                        ) : null}
                        {versionsQuery.isSuccess && versions.length === 0 ? (
                          <p className="empty-filter-state">
                            该测试点暂时没有可展示的版本记录。
                          </p>
                        ) : null}
                        <div className="version-list">
                          {versions.map((version) => (
                            <button
                              type="button"
                              key={version.id}
                              className={
                                selectedVersionNo === version.version_no
                                  ? "version-item selected"
                                  : "version-item"
                              }
                              onClick={() => {
                                setSelectedVersionNo(
                                  version.version_no === selectedVersionNo
                                    ? null
                                    : version.version_no,
                                );
                                setShowEditor(false);
                              }}
                            >
                              <strong>
                                v{version.version_no} ·{" "}
                                {version.change_source === "generated"
                                  ? "AI 生成"
                                  : version.change_source === "user_edit"
                                    ? "人工编辑"
                                    : "系统更新"}
                                {version.version_no === point.current_version_no
                                  ? " · 当前版本"
                                  : ""}
                              </strong>
                              <small>
                                {new Date(version.created_at).toLocaleString()}{" "}
                                · {version.change_summary || "无修改说明"}
                              </small>
                            </button>
                          ))}
                        </div>
                        {displayedVersion ? (
                          <div className="version-preview">
                            <div className="detail-header">
                              <h3>
                                版本 v{displayedVersion.version_no}
                                {displayedVersion.version_no ===
                                point.current_version_no
                                  ? "（当前版本）"
                                  : "（历史版本，只读）"}
                              </h3>
                              <small>
                                {new Date(
                                  displayedVersion.created_at,
                                ).toLocaleString()}
                              </small>
                            </div>
                            <div className="version-metadata-grid">
                              <div>
                                <small>版本来源</small>
                                <p>
                                  {displayedVersion.change_source ===
                                  "generated"
                                    ? "AI 生成"
                                    : displayedVersion.change_source ===
                                        "user_edit"
                                      ? "人工编辑"
                                      : "系统更新"}
                                </p>
                              </div>
                              <div>
                                <small>创建者 ID</small>
                                <p>{displayedVersion.created_by ?? "未记录"}</p>
                              </div>
                              <div>
                                <small>修改说明</small>
                                <p>
                                  {displayedVersion.change_summary ||
                                    "无修改说明"}
                                </p>
                              </div>
                              <div>
                                <small>内容 SHA-256</small>
                                <p className="version-hash">
                                  {displayedVersion.content_sha256}
                                </p>
                              </div>
                            </div>
                            <h4>版本完整内容</h4>
                            <div className="version-content-grid">
                              <div>
                                <small>测试点标题</small>
                                <p>{displayedVersion.content.title}</p>
                              </div>
                              <div>
                                <small>模块</small>
                                <p>
                                  {displayedVersion.module_name}（
                                  {displayedVersion.module_key}）
                                </p>
                              </div>
                              <div>
                                <small>AI point_id</small>
                                <p>{displayedVersion.content.point_id}</p>
                              </div>
                              <div>
                                <small>需求规则 ID</small>
                                <p>{displayedVersion.content.requirement_id}</p>
                              </div>
                              <div>
                                <small>测试类别 / 优先级</small>
                                <p>
                                  {displayedVersion.content.category} ·{" "}
                                  {displayedVersion.content.priority}
                                </p>
                              </div>
                              <div>
                                <small>测试目标</small>
                                <p>{displayedVersion.content.test_objective}</p>
                              </div>
                              <div>
                                <small>覆盖描述</small>
                                <p>
                                  {
                                    displayedVersion.content
                                      .coverage_description
                                  }
                                </p>
                              </div>
                              <div>
                                <small>来源规则原文</small>
                                <p>{displayedVersion.content.source_rule}</p>
                              </div>
                            </div>
                          </div>
                        ) : null}
                      </section>
                    </div>
                  ) : (
                    <section className="project-panel empty-state">
                      <h2>没有匹配的测试点</h2>
                      <p>调整左侧搜索词、测试类别或优先级筛选后继续查看。</p>
                    </section>
                  )}
                </BusinessSplitLayout>
              ) : null}
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
