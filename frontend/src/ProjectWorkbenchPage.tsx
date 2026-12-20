import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { getProjectWorkbenchSummary } from "./workbenchApi";
import type {
  WorkbenchAssetSummary,
  WorkbenchRequirementsSummary,
  WorkbenchSummaryEnvelope,
} from "./workbenchApi";

const batchStatusLabels: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  succeeded: "成功",
  partial: "部分成功",
  failed: "失败",
  cancelled: "已取消",
};
const taskStatusLabels: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  succeeded: "成功",
  partial: "部分成功",
  failed: "失败",
  cancel_requested: "正在取消",
  cancelled: "已取消",
};
const parseStatusLabels: Record<string, string> = {
  pending: "待解析",
  queued: "排队中",
  running: "解析中",
  succeeded: "解析成功",
  failed: "解析失败",
};
const analysisStatusLabels: Record<string, string> = {
  queued: "排队中",
  running: "分析中",
  succeeded: "分析成功",
  failed: "分析失败",
  cancelled: "已取消",
};

function formatDate(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat("zh-CN", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function CountGrid({
  counts,
  labels,
}: {
  counts: Record<string, number> | null | undefined;
  labels: Record<string, string>;
}) {
  if (!counts) return <p className="workbench-muted">暂无状态统计。</p>;
  return (
    <dl className="workbench-count-grid">
      {Object.entries(counts).map(([status, count]) => (
        <div key={status}>
          <dt>{labels[status] ?? status}</dt>
          <dd>{count}</dd>
        </div>
      ))}
    </dl>
  );
}

function RequirementsSection({
  summary,
  projectId,
  readOnly,
}: {
  summary: WorkbenchRequirementsSummary;
  projectId: string;
  readOnly: boolean;
}) {
  if (!summary.available) return <UnavailableSection />;
  return (
    <section
      className="workbench-card"
      aria-labelledby="workbench-requirements"
    >
      <div className="workbench-card-heading">
        <div>
          <h2 id="workbench-requirements">需求概况</h2>
          <p>当前项目需求文档、最新版本解析和分析记录。</p>
        </div>
        {!readOnly ? (
          <Link to={`/requirements?projectId=${projectId}`}>进入需求中心</Link>
        ) : null}
      </div>
      <div className="workbench-metrics">
        <Metric label="需求文档" value={summary.document_count} />
        <Metric
          label="尚无版本"
          value={summary.documents_without_version_count}
        />
        <Metric
          label="尚无当前分析"
          value={summary.documents_without_current_analysis_count}
        />
        <Metric label="待确认问题" value={summary.pending_confirmation_count} />
      </div>
      <div className="workbench-subsection">
        <h3>最新版本解析状态</h3>
        <CountGrid
          counts={summary.latest_version_parse_status_counts}
          labels={parseStatusLabels}
        />
      </div>
      <div className="workbench-subsection">
        <h3>当前分析状态</h3>
        <CountGrid
          counts={summary.current_analysis_status_counts}
          labels={analysisStatusLabels}
        />
      </div>
    </section>
  );
}

function AssetSection({
  title,
  headingId,
  href,
  summary,
  readOnly,
}: {
  title: string;
  headingId: string;
  href: string;
  summary: WorkbenchAssetSummary;
  readOnly: boolean;
}) {
  if (!summary.available) return <UnavailableSection />;
  return (
    <section className="workbench-card" aria-labelledby={headingId}>
      <div className="workbench-card-heading">
        <div>
          <h2 id={headingId}>{title}</h2>
          <p>当前有效资产与生成批次概况。</p>
        </div>
        {!readOnly ? <Link to={href}>进入中心</Link> : null}
      </div>
      <div className="workbench-metrics">
        <Metric label="有效资产" value={summary.active_count} />
        <Metric
          label="生成批次"
          value={Object.values(
            summary.generation_batch_status_counts ?? {},
          ).reduce((total, count) => total + count, 0)}
        />
      </div>
      <div className="workbench-subsection">
        <h3>批次状态</h3>
        <CountGrid
          counts={summary.generation_batch_status_counts}
          labels={batchStatusLabels}
        />
      </div>
      <div className="workbench-latest-batch">
        <h3>最近生成批次</h3>
        {summary.latest_batch ? (
          <dl>
            <div>
              <dt>批次编号</dt>
              <dd>#{summary.latest_batch.batch_no}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>
                {batchStatusLabels[summary.latest_batch.status] ??
                  summary.latest_batch.status}
              </dd>
            </div>
            <div>
              <dt>创建时间</dt>
              <dd>{formatDate(summary.latest_batch.created_at)}</dd>
            </div>
            <div>
              <dt>完成时间</dt>
              <dd>{formatDate(summary.latest_batch.finished_at)}</dd>
            </div>
          </dl>
        ) : (
          <p className="workbench-muted">暂无生成批次。</p>
        )}
      </div>
    </section>
  );
}

function Metric({
  label,
  value,
}: {
  label: string;
  value: number | null | undefined;
}) {
  return (
    <div className="workbench-metric">
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </div>
  );
}

function UnavailableSection() {
  return (
    <section
      className="workbench-card workbench-unavailable"
      aria-label="区域无权限"
    >
      <h2>该区域暂不可查看</h2>
      <p>当前账号没有此业务区域的读取权限。</p>
    </section>
  );
}

function SummaryContent({ response }: { response: WorkbenchSummaryEnvelope }) {
  const { project, requirements, test_points, test_cases, ai_tasks } =
    response.data;
  const readOnly = project.status === "archived";
  return (
    <div className="project-workbench">
      <div className="page-heading workbench-page-heading">
        <div>
          <small>PROJECT / {project.key}</small>
          <h1>{project.name}</h1>
          <p>{project.description || "暂无项目描述"}</p>
        </div>
        <div className="form-actions">
          {!readOnly ? (
            <Link
              className="secondary-button"
              to={`/projects/${project.id}`}
            >
              项目管理
            </Link>
          ) : null}
          <span className={`project-status ${project.status}`}>
            {project.status === "active" ? "进行中" : "已归档 · 只读"}
          </span>
        </div>
      </div>
      {project.status === "archived" ? (
        <p className="workbench-readonly-note" role="status">
          该项目已归档，当前工作台仅提供只读摘要，不提供业务操作入口。
        </p>
      ) : null}
      <div className="workbench-summary-grid">
        <RequirementsSection
          summary={requirements}
          projectId={project.id}
          readOnly={readOnly}
        />
        <AssetSection
          title="测试点概况"
          headingId="workbench-test-points"
          href={`/test-points?projectId=${project.id}`}
          summary={test_points}
          readOnly={readOnly}
        />
        <AssetSection
          title="测试用例概况"
          headingId="workbench-test-cases"
          href={`/test-cases?projectId=${project.id}`}
          summary={test_cases}
          readOnly={readOnly}
        />
        {!ai_tasks.available ? (
          <UnavailableSection />
        ) : (
          <section
            className="workbench-card"
            aria-labelledby="workbench-ai-tasks"
          >
            <div className="workbench-card-heading">
              <div>
                <h2 id="workbench-ai-tasks">AI 任务概况</h2>
                <p>项目级任务当前持久化状态统计。</p>
              </div>
              {!readOnly ? (
                <Link to={`/tasks?projectId=${project.id}`}>
                  进入 AI 任务中心
                </Link>
              ) : null}
            </div>
            <CountGrid
              counts={ai_tasks.status_counts}
              labels={taskStatusLabels}
            />
          </section>
        )}
      </div>
      <p className="workbench-generated-at">
        摘要生成于 {formatDate(response.data.generated_at)}
      </p>
    </div>
  );
}

export function ProjectWorkbenchPage() {
  const { projectId = "" } = useParams();
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const summaryQuery = useQuery({
    queryKey: ["project-workbench-summary", organizationId, projectId],
    queryFn: async () => {
      const response = await getProjectWorkbenchSummary(projectId);
      if (response.data.project.organization_id !== organizationId) {
        throw new Error(
          "该项目不属于当前组织，已阻止显示其他组织的工作台数据。",
        );
      }
      return response;
    },
    enabled: Boolean(organizationId && projectId),
    retry: false,
  });

  if (!organizationId) {
    return (
      <div className="project-panel empty-state">
        <h2>尚未选择组织</h2>
        <p>请先在页面顶部选择组织，再查看项目工作台。</p>
        <Link to="/projects">返回项目中心</Link>
      </div>
    );
  }
  if (!projectId) {
    return (
      <div className="project-panel error-state" role="alert">
        项目标识无效。
      </div>
    );
  }
  if (summaryQuery.isPending) {
    return (
      <div className="project-panel" role="status">
        正在加载项目工作台…
      </div>
    );
  }
  if (summaryQuery.isError) {
    return (
      <div className="project-panel error-state" role="alert">
        <h1>无法加载项目工作台</h1>
        <p>
          {summaryQuery.error instanceof Error
            ? summaryQuery.error.message
            : "请求失败，请稍后重试。"}
        </p>
        <button
          type="button"
          className="secondary-button"
          onClick={() => void summaryQuery.refetch()}
        >
          重试
        </button>
        <p>
          <Link to="/projects">返回项目中心</Link>
        </p>
      </div>
    );
  }
  return <SummaryContent response={summaryQuery.data} />;
}
