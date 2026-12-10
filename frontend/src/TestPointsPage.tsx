import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import {
  listRequirementAnalyses,
  listRequirementDocuments,
} from "./requirementApi";
import {
  createTestPointGenerationBatch,
  getTestPoint,
  getTestPointGenerationBatch,
  getTestPointReadiness,
  listTestPointGenerationBatches,
  listTestPointVersions,
  listTestPoints,
  updateTestPoint,
} from "./testPointApi";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403) return "当前账号没有测试点读取、生成或编辑权限。";
    if (error.status === 404)
      return "项目、分析或测试点不存在，或你没有访问权限。";
    if (error.status === 409)
      return error.message || "数据已发生变化，请刷新后重试。";
    if (error.status === 422)
      return error.message || "提交内容不符合要求，请检查输入。";
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

function createSecureIdempotencyKey() {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi?.randomUUID) return cryptoApi.randomUUID();
  if (!cryptoApi?.getRandomValues) {
    throw new Error(
      "当前环境无法生成安全的幂等请求标识，请在支持安全随机数的浏览器中重试。",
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

function statusLabel(status: string) {
  const labels: Record<string, string> = {
    queued: "排队中",
    running: "处理中",
    succeeded: "已完成",
    partial: "部分完成",
    failed: "失败",
    cancelled: "已取消",
    generated: "AI 生成",
    user_edit: "人工修订",
    system_update: "系统更新",
  };
  return labels[status] ?? status;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function TestPointsPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const queryClient = useQueryClient();
  const [projectId, setProjectId] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [analysisId, setAnalysisId] = useState("");
  const [batchId, setBatchId] = useState("");
  const [pointId, setPointId] = useState("");
  const [selectedVersionNo, setSelectedVersionNo] = useState<number | null>(
    null,
  );
  const [profile, setProfile] = useState("default");
  const [generationKey, setGenerationKey] = useState<string | null>(null);
  const [includeBoundary, setIncludeBoundary] = useState(true);
  const [includeNegative, setIncludeNegative] = useState(true);
  const [editing, setEditing] = useState(false);
  const [contentText, setContentText] = useState("");
  const [changeSummary, setChangeSummary] = useState("");
  const [editorError, setEditorError] = useState("");

  useEffect(() => {
    setProjectId("");
    setDocumentId("");
    setAnalysisId("");
    setBatchId("");
    setPointId("");
    setEditing(false);
  }, [organizationId]);

  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, "test-points"],
    queryFn: () => listProjects(organizationId!, 1, 100),
    enabled: Boolean(organizationId),
  });
  const documentsQuery = useQuery({
    queryKey: ["requirement-documents", projectId],
    queryFn: () => listRequirementDocuments(projectId),
    enabled: Boolean(projectId),
  });
  const analysesQuery = useQuery({
    queryKey: ["requirement-analyses", projectId, documentId],
    queryFn: () => listRequirementAnalyses(projectId, documentId),
    enabled: Boolean(projectId && documentId),
  });
  const readinessQuery = useQuery({
    queryKey: ["test-point-readiness", projectId, analysisId],
    queryFn: () => getTestPointReadiness(projectId, analysisId),
    enabled: Boolean(projectId && analysisId),
  });
  const batchesQuery = useQuery({
    queryKey: ["test-point-batches", projectId],
    queryFn: () => listTestPointGenerationBatches(projectId),
    enabled: Boolean(projectId),
  });
  const batchQuery = useQuery({
    queryKey: ["test-point-batch", projectId, batchId],
    queryFn: () => getTestPointGenerationBatch(projectId, batchId),
    enabled: Boolean(projectId && batchId),
    refetchInterval: (query) => {
      const status = query.state.data?.data.status;
      return status === "queued" || status === "running" ? 2000 : false;
    },
  });
  const batch = batchQuery.data?.data;
  const pointsQuery = useQuery({
    queryKey: ["test-points", projectId, batchId],
    queryFn: () => listTestPoints(projectId, batchId),
    enabled: Boolean(
      projectId &&
      batchId &&
      batch &&
      ["succeeded", "partial"].includes(batch.status),
    ),
  });
  const pointQuery = useQuery({
    queryKey: ["test-point", projectId, pointId],
    queryFn: () => getTestPoint(projectId, pointId),
    enabled: Boolean(projectId && pointId),
  });
  const versionsQuery = useQuery({
    queryKey: ["test-point-versions", projectId, pointId],
    queryFn: () => listTestPointVersions(projectId, pointId),
    enabled: Boolean(projectId && pointId),
  });
  useEffect(() => {
    setDocumentId("");
    setAnalysisId("");
    setBatchId("");
    setPointId("");
    setEditing(false);
  }, [projectId]);

  useEffect(() => {
    setAnalysisId("");
  }, [documentId]);

  useEffect(() => {
    setPointId("");
    setEditing(false);
  }, [batchId]);

  useEffect(() => {
    const first = pointsQuery.data?.data[0];
    if (first && !pointId) setPointId(first.id);
  }, [pointsQuery.data, pointId]);

  useEffect(() => {
    const point = pointQuery.data?.data;
    if (point) {
      setContentText(JSON.stringify(point.content, null, 2));
      setChangeSummary("");
      setEditorError("");
      setSelectedVersionNo(point.current_version_no);
    }
  }, [pointQuery.data]);

  useEffect(() => {
    setGenerationKey(null);
  }, [
    projectId,
    analysisId,
    profile,
    includeBoundary,
    includeNegative,
    readinessQuery.data?.data.clarification_revision,
  ]);

  const generateMutation = useMutation({
    mutationFn: async (idempotencyKey: string) => {
      const readiness = readinessQuery.data?.data;
      if (!readiness) throw new Error("尚未取得测试点生成准入状态。");
      return createTestPointGenerationBatch(
        projectId,
        analysisId,
        {
          generation_profile: profile.trim() || "default",
          expected_clarification_revision: readiness.clarification_revision,
          options: {
            include_boundary_cases: includeBoundary,
            include_negative_cases: includeNegative,
          },
        },
        idempotencyKey,
      );
    },
    onSuccess: async (result) => {
      setGenerationKey(null);
      setBatchId(result.data.resource_id);
      setPointId("");
      await queryClient.invalidateQueries({
        queryKey: ["test-point-batches", projectId],
      });
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        setGenerationKey(null);
        await queryClient.invalidateQueries({
          queryKey: ["test-point-readiness", projectId, analysisId],
        });
      }
    },
  });

  const editMutation = useMutation({
    mutationFn: (input: {
      expected_version_no: number;
      content: Record<string, unknown>;
    }) =>
      updateTestPoint(projectId, pointId, {
        ...input,
        change_summary: changeSummary.trim() || null,
      }),
    onSuccess: async (result) => {
      setContentText(JSON.stringify(result.data.content, null, 2));
      setEditing(false);
      setEditorError("");
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["test-point", projectId, pointId],
        }),
        queryClient.invalidateQueries({
          queryKey: ["test-point-versions", projectId, pointId],
        }),
        queryClient.invalidateQueries({
          queryKey: ["test-points", projectId, batchId],
        }),
      ]);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: ["test-point", projectId, pointId],
          }),
          queryClient.invalidateQueries({
            queryKey: ["test-point-versions", projectId, pointId],
          }),
        ]);
      }
    },
  });

  function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const point = pointQuery.data?.data;
    if (!point) return;
    try {
      const parsed: unknown = JSON.parse(contentText);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setEditorError("测试点内容必须是 JSON 对象。");
        return;
      }
      setEditorError("");
      editMutation.mutate({
        expected_version_no: point.current_version_no,
        content: parsed as Record<string, unknown>,
      });
    } catch {
      setEditorError("JSON 格式无效，请检查后再保存。");
    }
  }

  const projects = projectsQuery.data?.data ?? [];
  const documents = documentsQuery.data?.data ?? [];
  const analyses = analysesQuery.data?.data ?? [];
  const readiness = readinessQuery.data?.data;
  const batches = batchesQuery.data?.data ?? [];
  const points = pointsQuery.data?.data ?? [];
  const point = pointQuery.data?.data;
  const versions = versionsQuery.data?.data ?? [];
  const selectedVersion = versions.find(
    (item) => item.version_no === selectedVersionNo,
  );

  return (
    <section className="projects-page test-points-page">
      <div className="page-heading">
        <div>
          <small>QUALITY ASSETS / TEST POINTS</small>
          <h1>测试点中心</h1>
          <p>基于已完成的需求分析和问题澄清，生成、查看并版本化维护测试点。</p>
        </div>
      </div>

      {!organizationId ? (
        <div className="project-panel empty-state">
          <h2>尚未选择组织</h2>
          <p>请先在页面顶部选择组织，再进入测试点工作区。</p>
        </div>
      ) : null}

      {organizationId && projectsQuery.isError ? (
        <div className="project-panel error-state" role="alert">
          <h2>项目列表加载失败</h2>
          <p>{errorMessage(projectsQuery.error)}</p>
        </div>
      ) : null}

      {organizationId ? (
        <section
          className="project-panel test-point-workspace"
          aria-label="测试点生成准入"
        >
          <h2>生成测试点</h2>
          <div className="test-point-selectors">
            <label>
              项目
              <select
                value={projectId}
                onChange={(event) => setProjectId(event.target.value)}
              >
                <option value="">请选择项目</option>
                {projects.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}（{item.key}）
                  </option>
                ))}
              </select>
            </label>
            <label>
              需求文档
              <select
                value={documentId}
                onChange={(event) => setDocumentId(event.target.value)}
                disabled={!projectId}
              >
                <option value="">请选择需求文档</option>
                {documents.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              需求分析
              <select
                value={analysisId}
                onChange={(event) => setAnalysisId(event.target.value)}
                disabled={!documentId}
              >
                <option value="">请选择分析修订</option>
                {analyses.map((item) => (
                  <option key={item.id} value={item.id}>
                    修订 {item.revision_no} · {statusLabel(item.status)}
                    {item.is_current ? " · 当前" : ""}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {analysisId && readinessQuery.isPending ? (
            <p role="status">正在检查生成准入…</p>
          ) : null}
          {analysisId && readinessQuery.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(readinessQuery.error)}
            </p>
          ) : null}
          {readiness ? (
            <div className="readiness-panel" aria-live="polite">
              <div className="readiness-heading">
                <strong>
                  {readiness.can_generate_test_points
                    ? "已满足生成条件"
                    : "暂不能生成测试点"}
                </strong>
                <span>澄清聚合修订号：{readiness.clarification_revision}</span>
              </div>
              {readiness.blockers.length ? (
                <ul>
                  {readiness.blockers.map((blocker) => (
                    <li key={blocker.code}>
                      <strong>{blocker.code}</strong>：{blocker.message}
                      {blocker.question_ids?.length ? (
                        <span>
                          （{blocker.question_ids.length} 个问题待处理）
                        </span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>服务端仍会在创建事务中重新检查全部问题状态与澄清修订号。</p>
              )}
              <div className="test-point-generation-options">
                <label>
                  生成配置
                  <input
                    value={profile}
                    maxLength={60}
                    onChange={(event) => setProfile(event.target.value)}
                  />
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={includeBoundary}
                    onChange={(event) =>
                      setIncludeBoundary(event.target.checked)
                    }
                  />
                  包含边界测试点
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={includeNegative}
                    onChange={(event) =>
                      setIncludeNegative(event.target.checked)
                    }
                  />
                  包含负向测试点
                </label>
                <button
                  type="button"
                  className="primary-button"
                  disabled={
                    !readiness.can_generate_test_points ||
                    generateMutation.isPending
                  }
                  onClick={() => {
                    const key = generationKey ?? createSecureIdempotencyKey();
                    setGenerationKey(key);
                    generateMutation.mutate(key);
                  }}
                >
                  {generateMutation.isPending ? "正在提交…" : "生成测试点"}
                </button>
              </div>
              {generateMutation.isError ? (
                <p className="form-error" role="alert">
                  {errorMessage(generateMutation.error)}
                </p>
              ) : null}
            </div>
          ) : null}
        </section>
      ) : null}

      {projectId ? (
        <section className="project-panel" aria-label="生成批次列表">
          <div className="section-heading">
            <div>
              <h2>生成批次</h2>
              <p>当前项目中已创建的测试点生成批次。</p>
            </div>
            <button
              type="button"
              className="secondary-button"
              onClick={() => void batchesQuery.refetch()}
            >
              刷新
            </button>
          </div>
          {batchesQuery.isPending ? (
            <p role="status">正在加载生成批次…</p>
          ) : null}
          {batchesQuery.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(batchesQuery.error)}
            </p>
          ) : null}
          {!batchesQuery.isPending &&
          !batchesQuery.isError &&
          batches.length === 0 ? (
            <p className="empty-state">当前项目还没有测试点生成批次。</p>
          ) : null}
          {batches.length ? (
            <div className="test-point-batch-list">
              {batches.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={
                    batchId === item.id
                      ? "test-point-batch selected"
                      : "test-point-batch"
                  }
                  onClick={() => setBatchId(item.id)}
                >
                  <strong>批次 #{item.batch_no}</strong>
                  <span>{statusLabel(item.status)}</span>
                  <small>{formatDate(item.created_at)}</small>
                </button>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {batchId ? (
        <section className="project-panel" aria-label="生成批次详情">
          {batchQuery.isPending ? <p role="status">正在加载批次详情…</p> : null}
          {batchQuery.isError ? (
            <p className="form-error" role="alert">
              {errorMessage(batchQuery.error)}
            </p>
          ) : null}
          {batch ? (
            <>
              <div className="section-heading">
                <div>
                  <h2>批次 #{batch.batch_no}</h2>
                  <p>
                    状态：{statusLabel(batch.status)} · 来源澄清修订：
                    {batch.clarification_revision}
                  </p>
                </div>
                <small>上下文 SHA-256：{batch.context_sha256}</small>
              </div>
              {batch.status === "failed" ? (
                <p className="form-error" role="alert">
                  {String(
                    batch.result_summary.error_message ??
                      "测试点生成失败，请检查任务状态后重试。",
                  )}
                </p>
              ) : null}
              {batch.status === "queued" || batch.status === "running" ? (
                <p role="status">生成任务正在执行，页面会自动刷新批次状态。</p>
              ) : null}
              {batch.status === "partial" ? (
                <p role="status">
                  本批次部分生成成功，请检查已生成的测试点及结果摘要。
                </p>
              ) : null}
              {batch.status === "succeeded" || batch.status === "partial" ? (
                <>
                  {pointsQuery.isPending ? (
                    <p role="status">正在加载测试点…</p>
                  ) : null}
                  {pointsQuery.isError ? (
                    <p className="form-error" role="alert">
                      {errorMessage(pointsQuery.error)}
                    </p>
                  ) : null}
                  {points.length === 0 && !pointsQuery.isPending ? (
                    <p className="empty-state">
                      该批次没有可展示的有效测试点。
                    </p>
                  ) : null}
                  {points.length ? (
                    <div className="test-point-results">
                      <div className="test-point-list" aria-label="测试点列表">
                        {points.map((item) => (
                          <button
                            type="button"
                            key={item.id}
                            className={
                              pointId === item.id
                                ? "test-point-row selected"
                                : "test-point-row"
                            }
                            onClick={() => setPointId(item.id)}
                          >
                            <strong>
                              {String(item.content.title ?? item.point_key)}
                            </strong>
                            <span>
                              {String(item.content.priority ?? "未设置优先级")}
                            </span>
                            <small>
                              {item.point_key} · V{item.current_version_no}
                            </small>
                          </button>
                        ))}
                      </div>
                      <div className="test-point-detail">
                        {pointQuery.isPending ? (
                          <p role="status">正在加载测试点详情…</p>
                        ) : null}
                        {pointQuery.isError ? (
                          <p className="form-error" role="alert">
                            {errorMessage(pointQuery.error)}
                          </p>
                        ) : null}
                        {point ? (
                          <>
                            <div className="section-heading">
                              <div>
                                <h3>
                                  {String(
                                    point.content.title ?? point.point_key,
                                  )}
                                </h3>
                                <p>
                                  {point.point_key} · 当前版本 V
                                  {point.current_version_no}
                                </p>
                              </div>
                              <button
                                type="button"
                                className="secondary-button"
                                onClick={() => setEditing((value) => !value)}
                              >
                                {editing ? "取消编辑" : "编辑并追加版本"}
                              </button>
                            </div>
                            {editing ? (
                              <form
                                className="test-point-editor"
                                onSubmit={submitEdit}
                              >
                                <label>
                                  测试点内容（JSON 对象）
                                  <textarea
                                    rows={14}
                                    value={contentText}
                                    onChange={(event) =>
                                      setContentText(event.target.value)
                                    }
                                    spellCheck={false}
                                  />
                                </label>
                                <label>
                                  修订说明
                                  <input
                                    value={changeSummary}
                                    maxLength={2000}
                                    onChange={(event) =>
                                      setChangeSummary(event.target.value)
                                    }
                                    placeholder="说明本次修订内容（选填）"
                                  />
                                </label>
                                {editorError || editMutation.isError ? (
                                  <p className="form-error" role="alert">
                                    {editorError ||
                                      errorMessage(editMutation.error)}
                                  </p>
                                ) : null}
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
                                    disabled={editMutation.isPending}
                                  >
                                    {editMutation.isPending
                                      ? "正在保存…"
                                      : "保存新版本"}
                                  </button>
                                </div>
                              </form>
                            ) : (
                              <dl className="test-point-fields">
                                {[
                                  "requirement_id",
                                  "category",
                                  "test_objective",
                                  "coverage_description",
                                  "priority",
                                  "source_rule",
                                ].map((field) => (
                                  <div key={field}>
                                    <dt>{field}</dt>
                                    <dd>
                                      {String(point.content[field] ?? "—")}
                                    </dd>
                                  </div>
                                ))}
                              </dl>
                            )}
                            <div className="test-point-version-history">
                              <h4>版本历史</h4>
                              {versionsQuery.isPending ? (
                                <p role="status">正在加载版本历史…</p>
                              ) : null}
                              {versionsQuery.isError ? (
                                <p className="form-error" role="alert">
                                  {errorMessage(versionsQuery.error)}
                                </p>
                              ) : null}
                              {versions.map((version) => (
                                <button
                                  type="button"
                                  key={version.id}
                                  className={
                                    selectedVersionNo === version.version_no
                                      ? "test-point-version-row selected"
                                      : "test-point-version-row"
                                  }
                                  aria-pressed={
                                    selectedVersionNo === version.version_no
                                  }
                                  onClick={() =>
                                    setSelectedVersionNo(version.version_no)
                                  }
                                >
                                  <strong>V{version.version_no}</strong>
                                  <span>
                                    {statusLabel(version.change_source)}
                                  </span>
                                  <small>
                                    {version.change_summary || "无修订说明"} ·{" "}
                                    {formatDate(version.created_at)}
                                  </small>
                                  <small>
                                    SHA-256：{version.content_sha256}
                                  </small>
                                </button>
                              ))}
                              {selectedVersion ? (
                                <pre className="test-point-version-content">
                                  {JSON.stringify(
                                    selectedVersion.content,
                                    null,
                                    2,
                                  )}
                                </pre>
                              ) : null}
                            </div>
                          </>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </>
              ) : null}
            </>
          ) : null}
        </section>
      ) : null}
    </section>
  );
}
