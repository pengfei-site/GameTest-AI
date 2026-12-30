import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  BusinessPageHeader,
  BusinessPageToolbar,
  BusinessSplitLayout,
} from "./BusinessPageLayout";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { listProjects } from "./projectApi";
import { listTestPointBatches } from "./testPointApi";
import {
  createTestCaseGenerationBatch,
  exportTestCaseBatch,
  getTestCaseBatch,
  getTestCaseItem,
  getTestCase,
  listGeneratedTestCases,
  listTestCaseBatches,
  listTestCaseItems,
  listTestCaseVersions,
  updateTestCase,
  type TestCase,
  type TestCaseContent,
  type TestCaseGenerationBatch,
  type TestCaseVersion,
} from "./testCaseApi";

const PAGE_SIZE = 20;

function messageOf(error: unknown) {
  if (error instanceof ApiError) {
    const body = error.body as { detail?: unknown } | undefined;
    const detail = body?.detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const payload = detail as {
        code?: unknown;
        message?: unknown;
        errors?: unknown;
      };
      const parts: string[] = [];
      if (typeof payload.message === "string") parts.push(payload.message);
      else if (typeof payload.code === "string") parts.push(payload.code);
      if (Array.isArray(payload.errors)) {
        for (const issue of payload.errors) {
          if (!issue || typeof issue !== "object") continue;
          const entry = issue as {
            field?: unknown;
            message?: unknown;
            code?: unknown;
          };
          const label =
            typeof entry.field === "string" ? `${entry.field}: ` : "";
          const text =
            typeof entry.message === "string"
              ? entry.message
              : typeof entry.code === "string"
                ? entry.code
                : "";
          if (text) parts.push(`${label}${text}`);
        }
      }
      if (parts.length) return parts.join("；");
    }
    if (error.status === 401) return "登录状态已失效，请重新登录。";
    if (error.status === 403 || error.status === 404)
      return "当前账号无权访问该资源，或资源已不存在。";
    if (error.status === 409)
      return error.message || "资源版本或幂等请求发生冲突，请刷新后重试。";
    if (error.status === 422)
      return error.message || "服务端校验未通过，请检查内容和来源。";
    if (error.status === 503)
      return error.message || "AI 凭据或 SecretStore 当前不可用。";
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试。";
}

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

function statusText(status: string) {
  const names: Record<string, string> = {
    queued: "排队中",
    running: "执行中",
    succeeded: "成功",
    partial: "部分成功",
    failed: "失败",
    cancelled: "已取消",
    pending: "等待执行",
  };
  return names[status] ?? status;
}

function jsonText(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2);
}

function initialContent(item: TestCase | undefined): TestCaseContent | null {
  return item ? structuredClone(item.current_content) : null;
}

export function TestCaseCenterPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const queryClient = useQueryClient();
  const initialSearchParams = new URLSearchParams(window.location.search);
  const deepLinkBatchId = initialSearchParams.get("batchId") ?? "";
  const [projectChoice, setProjectChoice] = useState(
    () => initialSearchParams.get("projectId") ?? "",
  );
  const [sourceBatchChoice, setSourceBatchChoice] = useState("");
  const [batchChoice, setBatchChoice] = useState(deepLinkBatchId);
  const [caseChoice, setCaseChoice] = useState("");
  const [batchPage, setBatchPage] = useState(1);
  const [itemPage, setItemPage] = useState(1);
  const [casePage, setCasePage] = useState(1);
  const [versionPage, setVersionPage] = useState(1);
  const [includeTestData, setIncludeTestData] = useState(true);
  const [includePreconditions, setIncludePreconditions] = useState(true);
  const [draft, setDraft] = useState<TestCaseContent | null>(null);
  const [changeSummary, setChangeSummary] = useState("");
  const [testDataText, setTestDataText] = useState("{}");
  const [editorError, setEditorError] = useState("");
  const [showEditor, setShowEditor] = useState(false);
  const [editConflict, setEditConflict] = useState(false);
  const preserveDraftOnConflict = useRef(false);
  const generationIntentKey = useRef<{ signature: string; key: string } | null>(
    null,
  );
  const [selectedVersionNo, setSelectedVersionNo] = useState<number | null>(
    null,
  );

  useEffect(() => {
    setProjectChoice(initialSearchParams.get("projectId") ?? "");
    setSourceBatchChoice("");
    setBatchChoice(deepLinkBatchId);
    setCaseChoice("");
    setBatchPage(1);
    setItemPage(1);
    setCasePage(1);
    setVersionPage(1);
    setShowEditor(false);
    setEditConflict(false);
    setDraft(null);
  }, [organizationId]);

  const projectsQuery = useQuery({
    queryKey: ["projects", organizationId, "test-case-center"],
    queryFn: () => listProjects(organizationId!, 1, 100),
    enabled: Boolean(organizationId),
  });
  const projects = useMemo(
    () => projectsQuery.data?.data ?? [],
    [projectsQuery.data],
  );
  const projectId =
    projects.find((item) => item.id === projectChoice)?.id ??
    projects[0]?.id ??
    "";

  useEffect(() => {
    if (projectChoice && !projects.some((item) => item.id === projectChoice))
      setProjectChoice("");
  }, [projectChoice, projects]);

  const sourceBatchesQuery = useQuery({
    queryKey: ["test-point-batches", projectId, "test-case-source"],
    queryFn: () => listTestPointBatches(projectId),
    enabled: Boolean(projectId),
  });
  const sourceBatches = useMemo(
    () => sourceBatchesQuery.data?.data ?? [],
    [sourceBatchesQuery.data],
  );
  const sourceBatch =
    sourceBatches.find((item) => item.id === sourceBatchChoice) ??
    sourceBatches[0];
  useEffect(() => {
    if (
      sourceBatchChoice &&
      !sourceBatches.some((item) => item.id === sourceBatchChoice)
    )
      setSourceBatchChoice("");
  }, [sourceBatchChoice, sourceBatches]);

  const batchesQuery = useQuery({
    queryKey: ["test-case-batches", organizationId, projectId, batchPage],
    queryFn: () => listTestCaseBatches(projectId, batchPage, PAGE_SIZE),
    enabled: Boolean(projectId),
  });
  const batches = useMemo(
    () => batchesQuery.data?.data ?? [],
    [batchesQuery.data],
  );
  const selectedBatch =
    batches.find((item) => item.id === batchChoice) ??
    (batchChoice ? undefined : batches[0]);
  const batchId = batchChoice || selectedBatch?.id || "";

  useEffect(() => {
    if (
      batchChoice &&
      batchChoice !== deepLinkBatchId &&
      !batches.some((item) => item.id === batchChoice)
    )
      setBatchChoice("");
  }, [batchChoice, batches, deepLinkBatchId]);

  useEffect(() => {
    setItemPage(1);
    setCasePage(1);
    setVersionPage(1);
    setCaseChoice("");
  }, [batchId]);

  const batchDetailQuery = useQuery({
    queryKey: ["test-case-batch", projectId, batchId],
    queryFn: () => getTestCaseBatch(projectId, batchId),
    enabled: Boolean(projectId && batchId),
    refetchInterval: (query) => {
      const status = (
        query.state.data as { data?: TestCaseGenerationBatch } | undefined
      )?.data?.status;
      return status === "queued" || status === "running" ? 2000 : false;
    },
  });
  const batchDetail =
    batchDetailQuery.data?.data ??
    (batchChoice === deepLinkBatchId && deepLinkBatchId
      ? undefined
      : selectedBatch);
  const previousBatchState = useRef<{
    batchId: string;
    status?: string;
  } | null>(null);
  useEffect(() => {
    const currentStatus = batchDetail?.status;
    const previous = previousBatchState.current;
    if (
      previous?.batchId === batchId &&
      (previous.status === "queued" || previous.status === "running") &&
      currentStatus &&
      currentStatus !== "queued" &&
      currentStatus !== "running"
    ) {
      void queryClient.invalidateQueries({
        queryKey: ["test-cases", projectId, batchId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["test-case-batches", organizationId, projectId],
      });
    }
    previousBatchState.current = { batchId, status: currentStatus };
  }, [batchDetail?.status, batchId, organizationId, projectId, queryClient]);

  const itemsQuery = useQuery({
    queryKey: ["test-case-items", projectId, batchId, itemPage],
    queryFn: () => listTestCaseItems(projectId, batchId, itemPage, PAGE_SIZE),
    enabled: Boolean(projectId && batchId),
    refetchInterval:
      batchDetail?.status === "queued" || batchDetail?.status === "running"
        ? 2000
        : false,
  });
  const items = itemsQuery.data?.data ?? [];

  const casesQuery = useQuery({
    queryKey: ["test-cases", projectId, batchId, casePage],
    queryFn: () =>
      listGeneratedTestCases(projectId, batchId, casePage, PAGE_SIZE),
    enabled: Boolean(projectId && batchId),
  });
  const cases = useMemo(() => casesQuery.data?.data ?? [], [casesQuery.data]);
  const selectedCase = cases.find((item) => item.id === caseChoice) ?? cases[0];

  useEffect(() => {
    if (caseChoice && !cases.some((item) => item.id === caseChoice))
      setCaseChoice("");
  }, [caseChoice, cases]);

  const caseDetailQuery = useQuery({
    queryKey: ["test-case", projectId, selectedCase?.id],
    queryFn: () => getTestCase(projectId, selectedCase!.id),
    enabled: Boolean(projectId && selectedCase?.id),
  });
  const caseDetail = caseDetailQuery.data?.data ?? selectedCase;

  const itemDetailQuery = useQuery({
    queryKey: [
      "test-case-item",
      projectId,
      batchId,
      caseDetail?.generation_item_id,
    ],
    queryFn: () =>
      getTestCaseItem(projectId, batchId, caseDetail!.generation_item_id),
    enabled: Boolean(projectId && batchId && caseDetail?.generation_item_id),
  });
  const itemDetail = itemDetailQuery.data?.data;

  const versionsQuery = useQuery({
    queryKey: ["test-case-versions", projectId, caseDetail?.id, versionPage],
    queryFn: () =>
      listTestCaseVersions(projectId, caseDetail!.id, versionPage, PAGE_SIZE),
    enabled: Boolean(projectId && caseDetail?.id),
  });
  const versions = versionsQuery.data?.data ?? [];
  const displayedVersion: TestCaseVersion | undefined =
    selectedVersionNo === null
      ? versions[0]
      : versions.find((item) => item.version_no === selectedVersionNo);

  useEffect(() => {
    if (preserveDraftOnConflict.current) {
      preserveDraftOnConflict.current = false;
      return;
    }
    setDraft(initialContent(caseDetail));
    setTestDataText(jsonText(caseDetail?.current_content.test_data));
    setChangeSummary("");
    setEditorError("");
    setShowEditor(false);
    setEditConflict(false);
    setSelectedVersionNo(null);
  }, [caseDetail]);

  const generateMutation = useMutation({
    mutationFn: () => {
      if (!sourceBatch) throw new Error("请选择来源测试点批次。");
      const input = {
        generation_profile: "default",
        options: {
          include_test_data: includeTestData,
          include_preconditions: includePreconditions,
        },
        selection: { mode: "all_eligible" as const },
      };
      const signature = JSON.stringify({
        projectId,
        sourceBatchId: sourceBatch.id,
        input,
      });
      if (
        !generationIntentKey.current ||
        generationIntentKey.current.signature !== signature
      ) {
        generationIntentKey.current = {
          signature,
          key: crypto.randomUUID(),
        };
      }
      return createTestCaseGenerationBatch(
        projectId,
        sourceBatch.id,
        input,
        generationIntentKey.current.key,
      );
    },
    onSuccess: async (response) => {
      generationIntentKey.current = null;
      setBatchPage(1);
      await queryClient.invalidateQueries({
        queryKey: ["test-case-batches", organizationId, projectId],
      });
      setBatchChoice(response.data.resource_id);
    },
  });

  const exportMutation = useMutation({
    mutationFn: () => exportTestCaseBatch(projectId, batchId),
  });

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!caseDetail || !draft) throw new Error("当前没有可编辑的测试用例。");
      let testData: Record<string, unknown>;
      try {
        const parsed: unknown = JSON.parse(testDataText);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
          throw new Error("测试数据必须是 JSON 对象。");
        testData = parsed as Record<string, unknown>;
      } catch (error) {
        throw new Error(
          error instanceof Error ? error.message : "测试数据 JSON 格式无效。",
        );
      }
      return updateTestCase(projectId, caseDetail.id, {
        expected_version_no: caseDetail.current_version_no,
        content: { ...draft, test_data: testData },
        change_summary: changeSummary.trim() || null,
      });
    },
    onSuccess: async (response) => {
      queryClient.setQueryData(
        ["test-cases", projectId, batchId, casePage],
        (previous: { data: TestCase[]; meta: unknown } | undefined) =>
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
          queryKey: ["test-case", projectId, response.data.id],
        }),
        queryClient.invalidateQueries({
          queryKey: ["test-case-versions", projectId, response.data.id],
        }),
      ]);
      setDraft(structuredClone(response.data.current_content));
      setTestDataText(jsonText(response.data.current_content.test_data));
      setVersionPage(1);
      setChangeSummary("");
      setShowEditor(false);
      setEditConflict(false);
      setSelectedVersionNo(null);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        preserveDraftOnConflict.current = true;
        setEditConflict(true);
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: ["test-case", projectId, caseDetail?.id],
          }),
          queryClient.invalidateQueries({
            queryKey: ["test-case-versions", projectId, caseDetail?.id],
          }),
        ]);
      }
    },
  });

  function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setEditorError("");
    updateMutation.mutate();
  }

  function updateStep(
    index: number,
    field: "action" | "expected_result",
    value: string,
  ) {
    if (!draft) return;
    setDraft({
      ...draft,
      steps: draft.steps.map((step, i) =>
        i === index ? { ...step, [field]: value } : step,
      ),
    });
  }

  const eligibleSource =
    sourceBatch &&
    (sourceBatch.status === "succeeded" || sourceBatch.status === "partial");

  return (
    <section className="test-case-page business-page-layout">
      <BusinessPageHeader
        eyebrow="TEST ASSETS / TEST CASES"
        title="测试用例中心"
        description="从测试点批次生成用例，查看逐项执行结果、来源快照与不可变版本。"
      />

      {!organizationId ? (
        <section className="project-panel">
          <p>尚未选择组织，请先选择组织后再查看测试用例。</p>
        </section>
      ) : projectsQuery.isLoading ? (
        <section className="project-panel">正在加载项目…</section>
      ) : projectsQuery.isError ? (
        <section className="project-panel form-error" role="alert">
          {messageOf(projectsQuery.error)}{" "}
          <button
            className="secondary-button"
            onClick={() => void projectsQuery.refetch()}
          >
            重试
          </button>
        </section>
      ) : !projectId ? (
        <section className="project-panel">
          <p>当前组织暂无可用项目，请先创建项目。</p>
        </section>
      ) : (
        <>
          <section className="project-panel tc-generation">
            <div className="tc-panel-heading">
              <div>
                <h2>发起测试用例生成</h2>
                <p>选择已成功或部分成功的测试点批次；最终准入由服务端执行。</p>
              </div>
              <span
                className={eligibleSource ? "tc-status ready" : "tc-status"}
              >
                {sourceBatch ? statusText(sourceBatch.status) : "暂无来源批次"}
              </span>
            </div>
            {sourceBatchesQuery.isError ? (
              <p className="tc-error" role="alert">
                {messageOf(sourceBatchesQuery.error)}{" "}
                <button
                  type="button"
                  className="text-button"
                  onClick={() => void sourceBatchesQuery.refetch()}
                >
                  重试
                </button>
              </p>
            ) : null}
            <BusinessPageToolbar
              label="测试用例生成筛选"
              className="tc-toolbar"
            >
              <label>
                项目
                <select
                  value={projectId}
                  onChange={(event) => {
                    setProjectChoice(event.target.value);
                    setBatchChoice("");
                    setSourceBatchChoice("");
                    setBatchPage(1);
                  }}
                  aria-label="测试用例项目"
                >
                  {projects.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}（{item.key}）
                    </option>
                  ))}
                </select>
              </label>
              <label>
                来源测试点批次
                <select
                  value={sourceBatch?.id ?? ""}
                  onChange={(event) => setSourceBatchChoice(event.target.value)}
                  aria-label="来源测试点批次"
                >
                  {sourceBatches.map((item) => (
                    <option key={item.id} value={item.id}>
                      TP Batch #{item.batch_no} · {statusText(item.status)}
                    </option>
                  ))}
                </select>
              </label>
            </BusinessPageToolbar>
            <div className="tc-generation-options">
              <label>
                <input
                  type="checkbox"
                  checked={includePreconditions}
                  onChange={(event) =>
                    setIncludePreconditions(event.target.checked)
                  }
                />{" "}
                包含前置条件
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={includeTestData}
                  onChange={(event) => setIncludeTestData(event.target.checked)}
                />{" "}
                包含测试数据
              </label>
              <button
                className="primary-button"
                disabled={!eligibleSource || generateMutation.isPending}
                onClick={() => generateMutation.mutate()}
              >
                {generateMutation.isPending ? "正在提交…" : "生成测试用例"}
              </button>
            </div>
            {generateMutation.isError ? (
              <p className="tc-error" role="alert">
                {messageOf(generateMutation.error)}
              </p>
            ) : null}
            {generateMutation.isSuccess ? (
              <p className="tc-success" role="status">
                已提交生成任务：{generateMutation.data.data.task_id}
                。批次状态会自动刷新。
              </p>
            ) : null}
          </section>

          <BusinessSplitLayout
            className="tc-workspace"
            label="测试用例生成批次列表与详情"
          >
            <section className="project-panel tc-panel">
              <div className="tc-panel-heading">
                <div>
                  <h2>生成批次</h2>
                  <p>按创建时间倒序；批次状态来自服务端。</p>
                </div>
              </div>
              {batchesQuery.isLoading ? (
                <p>正在加载批次…</p>
              ) : batchesQuery.isError ? (
                <p className="tc-error" role="alert">
                  {messageOf(batchesQuery.error)}{" "}
                  <button
                    className="text-button"
                    onClick={() => void batchesQuery.refetch()}
                  >
                    重试
                  </button>
                </p>
              ) : batches.length === 0 ? (
                <p className="empty-filter-state">
                  当前项目还没有测试用例生成批次。
                </p>
              ) : (
                <div className="tc-list">
                  {batches.map((item) => (
                    <button
                      key={item.id}
                      className={
                        item.id === batchId
                          ? "tc-list-item selected"
                          : "tc-list-item"
                      }
                      onClick={() => {
                        setBatchChoice(item.id);
                        setSelectedVersionNo(null);
                      }}
                    >
                      <strong>TC Batch #{item.batch_no}</strong>
                      <span>{statusText(item.status)}</span>
                      <small>{dateText(item.created_at)}</small>
                      <small>
                        来源 G6 Batch：
                        {item.source_test_point_batch_id.slice(0, 8)}
                      </small>
                    </button>
                  ))}
                </div>
              )}
              <div className="tc-pagination">
                <button
                  className="secondary-button"
                  disabled={batchPage <= 1}
                  onClick={() => setBatchPage((page) => page - 1)}
                >
                  上一页
                </button>
                <span>第 {batchPage} 页</span>
                <button
                  className="secondary-button"
                  disabled={batches.length < PAGE_SIZE}
                  onClick={() => setBatchPage((page) => page + 1)}
                >
                  下一页
                </button>
              </div>
            </section>

            <div className="tc-detail-column">
              {!batchId ? (
                <section className="project-panel">
                  <p>选择或创建一个测试用例生成批次。</p>
                </section>
              ) : (
                <>
                  <section className="project-panel tc-panel">
                    <div className="tc-panel-heading">
                      <div>
                        <h2>批次执行摘要</h2>
                        <p>
                          批次 # {batchDetail?.batch_no ?? "—"} · Task{" "}
                          {batchDetail?.ai_task_id ?? "—"}
                        </p>
                      </div>
                      <div className="tc-panel-actions">
                        <span className="tc-status">
                          {statusText(batchDetail?.status ?? "unknown")}
                        </span>
                        {batchDetail?.can_export &&
                        [
                          "succeeded",
                          "partial",
                          "failed",
                          "cancelled",
                        ].includes(batchDetail.status) ? (
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={exportMutation.isPending}
                            onClick={() => exportMutation.mutate()}
                          >
                            {exportMutation.isPending
                              ? "正在导出…"
                              : "导出 XLSX"}
                          </button>
                        ) : null}
                      </div>
                    </div>
                    <div className="tc-meta-grid">
                      <div>
                        <small>来源测试点批次</small>
                        <strong>
                          {batchDetail?.source_test_point_batch_id ?? "—"}
                        </strong>
                      </div>
                      <div>
                        <small>创建时间</small>
                        <strong>{dateText(batchDetail?.created_at)}</strong>
                      </div>
                      <div>
                        <small>开始时间</small>
                        <strong>{dateText(batchDetail?.started_at)}</strong>
                      </div>
                      <div>
                        <small>完成时间</small>
                        <strong>{dateText(batchDetail?.finished_at)}</strong>
                      </div>
                    </div>
                    <details>
                      <summary>查看服务端 result_summary</summary>
                      <pre>{jsonText(batchDetail?.result_summary)}</pre>
                    </details>
                    {exportMutation.isError ? (
                      <p className="tc-error" role="alert">
                        {messageOf(exportMutation.error)}
                      </p>
                    ) : null}
                    {batchDetailQuery.isError ? (
                      <p className="tc-error" role="alert">
                        {messageOf(batchDetailQuery.error)}{" "}
                        <button
                          className="text-button"
                          onClick={() => void batchDetailQuery.refetch()}
                        >
                          重试
                        </button>
                      </p>
                    ) : null}
                  </section>

                  <section className="project-panel tc-panel">
                    <div className="tc-panel-heading">
                      <div>
                        <h2>逐测试点执行结果</h2>
                        <p>每条 Item 对应一份不可变来源 Snapshot。</p>
                      </div>
                    </div>
                    {itemsQuery.isLoading ? (
                      <p>正在加载执行结果…</p>
                    ) : itemsQuery.isError ? (
                      <p className="tc-error" role="alert">
                        {messageOf(itemsQuery.error)}{" "}
                        <button
                          className="text-button"
                          onClick={() => void itemsQuery.refetch()}
                        >
                          重试
                        </button>
                      </p>
                    ) : items.length === 0 ? (
                      <p className="empty-filter-state">
                        该批次暂时没有执行结果。
                      </p>
                    ) : (
                      <div className="tc-list">
                        {items.map((item) => (
                          <article className="tc-item" key={item.id}>
                            <div className="tc-panel-heading">
                              <strong>
                                {item.source_snapshot?.point_key ??
                                  "来源测试点"}{" "}
                                · {statusText(item.status)}
                              </strong>
                              <span>生成 {item.generated_count} 条</span>
                            </div>
                            {item.error_code || item.error_message ? (
                              <p className="tc-error">
                                {item.error_code ?? "GENERATION_FAILED"}：
                                {item.error_message}
                              </p>
                            ) : null}
                            <details>
                              <summary>Validator 结果与来源 Snapshot</summary>
                              <pre>
                                {jsonText({
                                  validation_summary: item.validation_summary,
                                  source_snapshot: item.source_snapshot,
                                })}
                              </pre>
                            </details>
                          </article>
                        ))}
                      </div>
                    )}
                    <div className="tc-pagination">
                      <button
                        className="secondary-button"
                        disabled={itemPage <= 1}
                        onClick={() => setItemPage((page) => page - 1)}
                      >
                        上一页
                      </button>
                      <span>第 {itemPage} 页</span>
                      <button
                        className="secondary-button"
                        disabled={items.length < PAGE_SIZE}
                        onClick={() => setItemPage((page) => page + 1)}
                      >
                        下一页
                      </button>
                    </div>
                  </section>

                  <section className="project-panel tc-panel">
                    <div className="tc-panel-heading">
                      <div>
                        <h2>测试用例</h2>
                        <p>
                          按批次查看生成的用例；当前版本与历史版本分开呈现。
                        </p>
                      </div>
                    </div>
                    {casesQuery.isLoading ? (
                      <p>正在加载测试用例…</p>
                    ) : casesQuery.isError ? (
                      <p className="tc-error" role="alert">
                        {messageOf(casesQuery.error)}{" "}
                        <button
                          className="text-button"
                          onClick={() => void casesQuery.refetch()}
                        >
                          重试
                        </button>
                      </p>
                    ) : cases.length === 0 ? (
                      <p className="empty-filter-state">
                        当前批次尚未生成可展示的测试用例。
                      </p>
                    ) : (
                      <BusinessSplitLayout
                        className="tc-case-grid"
                        label="测试用例列表与详情"
                      >
                        <div className="tc-list">
                          {cases.map((item) => (
                            <button
                              key={item.id}
                              className={
                                item.id === caseDetail?.id
                                  ? "tc-list-item selected"
                                  : "tc-list-item"
                              }
                              onClick={() => {
                                setCaseChoice(item.id);
                                setVersionPage(1);
                                setSelectedVersionNo(null);
                              }}
                            >
                              <strong>{item.case_key}</strong>
                              <span>{item.current_content.title}</span>
                              <small>
                                {item.current_content.priority} · V
                                {item.current_version_no}
                              </small>
                              <small>
                                所属模块：{item.module_name}（{item.module_key}
                                ）
                              </small>
                            </button>
                          ))}
                        </div>
                        <div className="tc-case-detail">
                          {caseDetailQuery.isLoading ? (
                            <p>正在加载用例详情…</p>
                          ) : caseDetailQuery.isError ? (
                            <p className="tc-error" role="alert">
                              {messageOf(caseDetailQuery.error)}{" "}
                              <button
                                className="text-button"
                                onClick={() => void caseDetailQuery.refetch()}
                              >
                                重试
                              </button>
                            </p>
                          ) : caseDetail ? (
                            <>
                              <div className="tc-panel-heading">
                                <div>
                                  <h3>{caseDetail.current_content.title}</h3>
                                  <p>
                                    {caseDetail.case_key} · 当前版本 V
                                    {caseDetail.current_version_no} ·{" "}
                                    {caseDetail.current_content.priority}
                                  </p>
                                  <p>
                                    所属模块：{caseDetail.module_name}（
                                    {caseDetail.module_key}）
                                  </p>
                                </div>
                                <button
                                  className="secondary-button"
                                  onClick={() => {
                                    setDraft(
                                      structuredClone(
                                        caseDetail.current_content,
                                      ),
                                    );
                                    setTestDataText(
                                      jsonText(
                                        caseDetail.current_content.test_data,
                                      ),
                                    );
                                    setShowEditor((value) => !value);
                                    setEditConflict(false);
                                  }}
                                >
                                  {" "}
                                  {showEditor ? "关闭编辑" : "编辑用例"}{" "}
                                </button>
                              </div>
                              <p>{caseDetail.current_content.objective}</p>
                              <div className="tc-content-grid">
                                <div>
                                  <small>前置条件</small>
                                  <ul>
                                    {caseDetail.current_content.preconditions.map(
                                      (item, i) => (
                                        <li key={i}>{item}</li>
                                      ),
                                    )}
                                  </ul>
                                </div>
                                <div>
                                  <small>后置条件</small>
                                  <ul>
                                    {caseDetail.current_content.postconditions.map(
                                      (item, i) => (
                                        <li key={i}>{item}</li>
                                      ),
                                    )}
                                  </ul>
                                </div>
                              </div>
                              <div className="tc-steps">
                                <h4>测试步骤与预期结果</h4>
                                {caseDetail.current_content.steps.map(
                                  (step) => (
                                    <article
                                      className="tc-step"
                                      key={step.step_no}
                                    >
                                      <strong>步骤 {step.step_no}</strong>
                                      <div>
                                        <small>操作</small>
                                        <p>{step.action}</p>
                                      </div>
                                      <div>
                                        <small>预期结果</small>
                                        <p>{step.expected_result}</p>
                                      </div>
                                    </article>
                                  ),
                                )}
                              </div>
                              <details>
                                <summary>测试数据</summary>
                                <pre>
                                  {jsonText(
                                    caseDetail.current_content.test_data,
                                  )}
                                </pre>
                              </details>
                              {itemDetail ? (
                                <details>
                                  <summary>
                                    来源追溯：
                                    {itemDetail.source_snapshot?.point_key ??
                                      "Snapshot"}
                                    {itemDetail.source_snapshot
                                      ? ` · ${itemDetail.source_snapshot.module_name}`
                                      : ""}
                                  </summary>
                                  <pre>
                                    {jsonText(itemDetail.source_snapshot)}
                                  </pre>
                                </details>
                              ) : itemDetailQuery.isError ? (
                                <p className="tc-error">
                                  {messageOf(itemDetailQuery.error)}
                                </p>
                              ) : null}
                              {showEditor && draft ? (
                                <form
                                  className="tc-editor"
                                  onSubmit={submitEdit}
                                >
                                  <h4>版本化编辑</h4>
                                  <label>
                                    用例标题
                                    <input
                                      required
                                      maxLength={200}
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
                                      value={draft.objective}
                                      onChange={(event) =>
                                        setDraft({
                                          ...draft,
                                          objective: event.target.value,
                                        })
                                      }
                                    />
                                  </label>
                                  <label>
                                    优先级
                                    <select
                                      value={draft.priority}
                                      onChange={(event) =>
                                        setDraft({
                                          ...draft,
                                          priority: event.target
                                            .value as TestCaseContent["priority"],
                                        })
                                      }
                                    >
                                      <option>P0</option>
                                      <option>P1</option>
                                      <option>P2</option>
                                      <option>P3</option>
                                    </select>
                                  </label>
                                  <label>
                                    前置条件（每行一项）
                                    <textarea
                                      rows={3}
                                      value={draft.preconditions.join("\n")}
                                      onChange={(event) =>
                                        setDraft({
                                          ...draft,
                                          preconditions: event.target.value
                                            .split("\n")
                                            .map((x) => x.trim())
                                            .filter(Boolean),
                                        })
                                      }
                                    />
                                  </label>
                                  <label>测试步骤</label>
                                  {draft.steps.map((step, index) => (
                                    <div
                                      className="tc-step-editor"
                                      key={step.step_no}
                                    >
                                      <strong>步骤 {index + 1}</strong>
                                      <label>
                                        操作
                                        <textarea
                                          required
                                          rows={2}
                                          value={step.action}
                                          onChange={(event) =>
                                            updateStep(
                                              index,
                                              "action",
                                              event.target.value,
                                            )
                                          }
                                        />
                                      </label>
                                      <label>
                                        预期结果
                                        <textarea
                                          required
                                          rows={2}
                                          value={step.expected_result}
                                          onChange={(event) =>
                                            updateStep(
                                              index,
                                              "expected_result",
                                              event.target.value,
                                            )
                                          }
                                        />
                                      </label>
                                      <button
                                        type="button"
                                        className="text-button"
                                        disabled={draft.steps.length <= 1}
                                        onClick={() =>
                                          setDraft({
                                            ...draft,
                                            steps: draft.steps
                                              .filter((_, i) => i !== index)
                                              .map((item, i) => ({
                                                ...item,
                                                step_no: i + 1,
                                              })),
                                          })
                                        }
                                      >
                                        删除此步骤
                                      </button>
                                    </div>
                                  ))}
                                  <button
                                    type="button"
                                    className="secondary-button"
                                    onClick={() =>
                                      setDraft({
                                        ...draft,
                                        steps: [
                                          ...draft.steps,
                                          {
                                            step_no: draft.steps.length + 1,
                                            action: "",
                                            expected_result: "",
                                          },
                                        ],
                                      })
                                    }
                                  >
                                    添加步骤
                                  </button>
                                  <label>
                                    后置条件（每行一项）
                                    <textarea
                                      rows={3}
                                      value={draft.postconditions.join("\n")}
                                      onChange={(event) =>
                                        setDraft({
                                          ...draft,
                                          postconditions: event.target.value
                                            .split("\n")
                                            .map((x) => x.trim())
                                            .filter(Boolean),
                                        })
                                      }
                                    />
                                  </label>
                                  <label>
                                    测试数据（JSON 对象）
                                    <textarea
                                      rows={5}
                                      value={testDataText}
                                      onChange={(event) =>
                                        setTestDataText(event.target.value)
                                      }
                                    />
                                  </label>
                                  <label>
                                    修改说明
                                    <input
                                      maxLength={2000}
                                      value={changeSummary}
                                      onChange={(event) =>
                                        setChangeSummary(event.target.value)
                                      }
                                    />
                                  </label>
                                  {editorError ? (
                                    <p className="tc-error" role="alert">
                                      {editorError}
                                    </p>
                                  ) : null}
                                  {updateMutation.isError ? (
                                    <p className="tc-error" role="alert">
                                      {messageOf(updateMutation.error)}
                                    </p>
                                  ) : null}
                                  {editConflict ? (
                                    <div className="tc-conflict" role="alert">
                                      <p>
                                        用例已被其他会话更新。当前服务器版本：V
                                        {caseDetail.current_version_no}
                                        。本地草稿已保留。
                                      </p>
                                      <button
                                        type="button"
                                        className="secondary-button"
                                        onClick={() => {
                                          setDraft(
                                            structuredClone(
                                              caseDetail.current_content,
                                            ),
                                          );
                                          setTestDataText(
                                            jsonText(
                                              caseDetail.current_content
                                                .test_data,
                                            ),
                                          );
                                          setChangeSummary("");
                                          setEditConflict(false);
                                        }}
                                      >
                                        放弃草稿并载入最新版本
                                      </button>
                                      <button
                                        type="button"
                                        className="primary-button"
                                        onClick={() => updateMutation.mutate()}
                                      >
                                        保留草稿并基于最新版本重试
                                      </button>
                                    </div>
                                  ) : null}
                                  <div className="form-actions">
                                    <button
                                      className="primary-button"
                                      type="submit"
                                      disabled={
                                        updateMutation.isPending || editConflict
                                      }
                                    >
                                      保存并创建新版本
                                    </button>
                                    <button
                                      type="button"
                                      className="secondary-button"
                                      onClick={() => setShowEditor(false)}
                                    >
                                      取消
                                    </button>
                                  </div>
                                </form>
                              ) : null}
                            </>
                          ) : (
                            <p>选择一条测试用例查看详情。</p>
                          )}
                        </div>
                      </BusinessSplitLayout>
                    )}
                    <div className="tc-pagination">
                      <button
                        className="secondary-button"
                        disabled={casePage <= 1}
                        onClick={() => setCasePage((page) => page - 1)}
                      >
                        上一页
                      </button>
                      <span>第 {casePage} 页</span>
                      <button
                        className="secondary-button"
                        disabled={cases.length < PAGE_SIZE}
                        onClick={() => setCasePage((page) => page + 1)}
                      >
                        下一页
                      </button>
                    </div>
                  </section>

                  {caseDetail ? (
                    <section className="project-panel tc-panel">
                      <div className="tc-panel-heading">
                        <div>
                          <h2>版本历史</h2>
                          <p>只读历史版本；每一步预期结果均保留原始结构。</p>
                        </div>
                      </div>
                      {versionsQuery.isError ? (
                        <p className="tc-error" role="alert">
                          {messageOf(versionsQuery.error)}{" "}
                          <button
                            className="text-button"
                            onClick={() => void versionsQuery.refetch()}
                          >
                            重试
                          </button>
                        </p>
                      ) : null}
                      <div className="tc-version-list">
                        {versions.map((version) => (
                          <button
                            key={version.id}
                            className={
                              version.version_no ===
                              (displayedVersion?.version_no ??
                                caseDetail.current_version_no)
                                ? "tc-list-item selected"
                                : "tc-list-item"
                            }
                            onClick={() =>
                              setSelectedVersionNo(version.version_no)
                            }
                          >
                            <strong>
                              V{version.version_no}
                              {version.version_no ===
                              caseDetail.current_version_no
                                ? " · 当前版本"
                                : ""}
                            </strong>
                            <small>
                              {version.change_source} ·{" "}
                              {dateText(version.created_at)} ·{" "}
                              {version.module_name}
                            </small>
                          </button>
                        ))}
                      </div>
                      {displayedVersion ? (
                        <div className="tc-version-preview">
                          <div className="tc-panel-heading">
                            <strong>V{displayedVersion.version_no}</strong>
                            <small>{displayedVersion.content_sha256}</small>
                          </div>
                          <p>
                            {displayedVersion.content.title} ·{" "}
                            {displayedVersion.content.priority}
                          </p>
                          <p>
                            版本归属模块：{displayedVersion.module_name}（
                            {displayedVersion.module_key}）
                          </p>
                          <p>
                            {displayedVersion.change_summary ?? "无修改说明"}
                          </p>
                          <p>
                            创建者：{displayedVersion.created_by ?? "—"} ·{" "}
                            {dateText(displayedVersion.created_at)}
                          </p>
                          {displayedVersion.content.steps.map((step) => (
                            <article className="tc-step" key={step.step_no}>
                              <strong>步骤 {step.step_no}</strong>
                              <p>操作：{step.action}</p>
                              <p>预期结果：{step.expected_result}</p>
                            </article>
                          ))}
                        </div>
                      ) : (
                        <p className="empty-filter-state">
                          当前页没有可展示的版本。
                        </p>
                      )}
                      <div className="tc-pagination">
                        <button
                          className="secondary-button"
                          disabled={versionPage <= 1}
                          onClick={() => {
                            setVersionPage((page) => page - 1);
                            setSelectedVersionNo(null);
                          }}
                        >
                          上一页
                        </button>
                        <span>第 {versionPage} 页</span>
                        <button
                          className="secondary-button"
                          disabled={versions.length < PAGE_SIZE}
                          onClick={() => {
                            setVersionPage((page) => page + 1);
                            setSelectedVersionNo(null);
                          }}
                        >
                          下一页
                        </button>
                      </div>
                    </section>
                  ) : null}
                </>
              )}
            </div>
          </BusinessSplitLayout>
        </>
      )}
    </section>
  );
}
