import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { ProjectWorkbenchPage } from "./ProjectWorkbenchPage";
import type { WorkbenchSummaryEnvelope } from "./workbenchApi";

const organizationId = "org-00000000-0000-4000-8000-000000000001";
const projectId = "project-00000000-0000-4000-8000-000000000001";

function summary(
  overrides: Record<string, unknown> = {},
): WorkbenchSummaryEnvelope {
  return {
    data: {
      project: {
        id: projectId,
        organization_id: organizationId,
        name: "移动端重构",
        key: "MOBILE_V2",
        description: "项目工作台测试",
        status: "active",
        created_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-02T00:00:00Z",
      },
      requirements: {
        available: true,
        document_count: 2,
        documents_without_version_count: 0,
        latest_version_parse_status_counts: {
          pending: 0,
          queued: 0,
          running: 0,
          succeeded: 2,
          failed: 0,
        },
        current_analysis_status_counts: {
          queued: 0,
          running: 0,
          succeeded: 2,
          failed: 0,
          cancelled: 0,
        },
        documents_without_current_analysis_count: 0,
        pending_confirmation_count: 3,
      },
      test_points: {
        available: true,
        active_count: 12,
        generation_batch_status_counts: {
          queued: 0,
          running: 1,
          succeeded: 2,
          partial: 0,
          failed: 0,
          cancelled: 0,
        },
        latest_batch: null,
      },
      test_cases: {
        available: true,
        active_count: 24,
        generation_batch_status_counts: {
          queued: 0,
          running: 0,
          succeeded: 2,
          partial: 0,
          failed: 0,
          cancelled: 0,
        },
        latest_batch: {
          id: "batch-1",
          batch_no: 2,
          status: "succeeded",
          created_at: "2026-12-02T00:00:00Z",
          finished_at: "2026-12-02T00:05:00Z",
        },
      },
      ai_tasks: {
        available: true,
        status_counts: {
          queued: 0,
          running: 0,
          succeeded: 3,
          partial: 0,
          failed: 1,
          cancel_requested: 0,
          cancelled: 0,
        },
      },
      generated_at: "2026-12-03T00:00:00Z",
      ...overrides,
    },
    meta: { request_id: null },
  };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/projects/${projectId}/workbench`]}>
        <Routes>
          <Route
            path="/projects/:projectId/workbench"
            element={<ProjectWorkbenchPage />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useAuthStore.getState().setAccessToken("workbench-test-token");
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [
        {
          id: organizationId,
          name: "测试组织",
          slug: "test-org",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    );
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useAuthStore.getState().clear();
});

describe("project workbench", () => {
  it("shows loading state before the summary response", () => {
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise(() => undefined));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("正在加载项目工作台");
  });

  it("renders summary metrics and distinguishes a missing latest batch", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(summary()), { status: 200 }),
    );
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    expect(screen.getByText("待确认问题")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "项目管理" })).toHaveAttribute(
      "href",
      `/projects/${projectId}`,
    );
    expect(screen.getByText("暂无生成批次。")).toBeInTheDocument();
    expect(screen.getAllByText("有效资产")).toHaveLength(2);
    expect(screen.getByText("正在取消")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "进入需求中心" })).toHaveAttribute(
      "href",
      `/requirements?projectId=${projectId}`,
    );
    expect(
      screen.getByRole("link", { name: "进入 AI 任务中心" }),
    ).toHaveAttribute("href", `/tasks?projectId=${projectId}`);
  });

  it("shows unavailable sections instead of treating permission denial as zero", async () => {
    const payload = summary();
    payload.data.requirements = { available: false };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(payload), { status: 200 }),
    );
    renderPage();
    expect(
      await screen.findAllByRole("region", { name: "区域无权限" }),
    ).toHaveLength(1);
    expect(screen.queryByText("需求文档")).not.toBeInTheDocument();
  });

  it("shows true zero values when a permitted section has no data", async () => {
    const payload = summary();
    payload.data.test_points = {
      available: true,
      active_count: 0,
      generation_batch_status_counts: {
        queued: 0,
        running: 0,
        succeeded: 0,
        partial: 0,
        failed: 0,
        cancelled: 0,
      },
      latest_batch: null,
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(payload), { status: 200 }),
    );
    renderPage();
    expect(
      await screen.findByRole("heading", { name: "测试点概况" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("0").length).toBeGreaterThan(0);
    expect(screen.getByText("暂无生成批次。")).toBeInTheDocument();
  });

  it("shows archived projects as read-only", async () => {
    const payload = summary();
    payload.data.project.status = "archived";
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(payload), { status: 200 }),
    );
    renderPage();
    expect(await screen.findByText("已归档 · 只读")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /创建|编辑|生成/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "项目管理" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "进入需求中心" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "进入测试点中心" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "进入测试用例中心" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "进入 AI 任务中心" }),
    ).not.toBeInTheDocument();
  });

  it("rejects a summary belonging to another organization", async () => {
    const payload = summary();
    payload.data.project.organization_id = "org-another";
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify(payload), { status: 200 }),
      );
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "已阻止显示其他组织的工作台数据",
    );
    expect(
      screen.queryByRole("heading", { name: "移动端重构" }),
    ).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("offers retry when the summary request fails", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "service unavailable" }), {
          status: 503,
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(summary()), { status: 200 }),
      );
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "service unavailable",
    );
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
