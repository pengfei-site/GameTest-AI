import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useAuthStore } from "./authStore";
import { ProjectDetailPage, ProjectsPage } from "./ProjectsPage";

const organizationId = "org-00000000-0000-4000-8000-000000000001";
const projectId = "project-00000000-0000-4000-8000-000000000001";

function project(overrides: Record<string, unknown> = {}) {
  return {
    id: projectId,
    organization_id: organizationId,
    name: "移动端重构",
    key: "MOBILE_V2",
    description: "移动端测试项目",
    status: "active",
    created_by: "user-1",
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    deleted_at: null,
    deleted_previous_status: null,
    ...overrides,
  };
}

function renderPage(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useAuthStore.getState().setAccessToken("project-test-token");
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

describe("project management pages", () => {
  it("loads projects from the currently selected organization", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          data: [project()],
          meta: { request_id: "req-1", page: 1, page_size: 20, total: 1 },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderPage("/projects");

    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /移动端重构/ })).toHaveAttribute(
      "href",
      `/projects/${projectId}/workbench`,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining(
        `/organizations/${organizationId}/projects?page=1&page_size=20`,
      ),
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });

  it("creates a project and refreshes the organization project list", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: [],
            meta: { request_id: "req-1", page: 1, page_size: 20, total: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project(),
            meta: { request_id: "req-2" },
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: [project()],
            meta: { request_id: "req-3", page: 1, page_size: 20, total: 1 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderPage("/projects");
    fireEvent.click(
      await screen.findByRole("button", { name: "创建第一个项目" }),
    );
    fireEvent.change(screen.getByLabelText("项目名称"), {
      target: { value: "移动端重构" },
    });
    fireEvent.change(screen.getByPlaceholderText("例如：MOBILE_V2"), {
      target: { value: "mobile_v2" },
    });
    fireEvent.change(screen.getByLabelText("项目描述"), {
      target: { value: "移动端测试项目" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建项目" }));

    await screen.findByRole("heading", { name: "移动端重构" });
    const createCall = fetchMock.mock.calls.find(
      (call) => call[1]?.method === "POST",
    );
    expect(createCall).toBeDefined();
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({
      name: "移动端重构",
      key: "MOBILE_V2",
      description: "移动端测试项目",
    });
  });

  it("rejects a project detail response owned by another organization", async () => {
    /** 验证项目详情响应的组织归属与当前组织不一致时不展示项目或写操作。 */
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          data: project({ organization_id: "org-another-organization" }),
          meta: { request_id: "req-cross-organization" },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderPage(`/projects/${projectId}`);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "该项目不属于当前组织，已阻止显示旧组织项目。",
    );
    expect(
      screen.queryByRole("heading", { name: "移动端重构" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "编辑项目" }),
    ).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("updates project status using the project detail endpoint", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project(),
            meta: { request_id: "req-1" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project({ status: "archived" }),
            meta: { request_id: "req-2" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderPage(`/projects/${projectId}`);
    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "归档项目" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
    const updateCall = fetchMock.mock.calls[1];
    expect(updateCall).toBeDefined();
    if (!updateCall) throw new Error("Expected project update request");
    expect(updateCall[0]).toContain(`/projects/${projectId}`);
    expect(updateCall[1]?.method).toBe("PATCH");
    expect(JSON.parse(String(updateCall[1]?.body))).toEqual({
      status: "archived",
    });
  });

  it("updates project metadata and clears an existing description", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project(),
            meta: { request_id: "req-1" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project({ name: "新项目名称", description: null }),
            meta: { request_id: "req-2" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderPage(`/projects/${projectId}`);
    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑项目" }));
    fireEvent.change(screen.getByLabelText("项目名称"), {
      target: { value: "新项目名称" },
    });
    fireEvent.change(screen.getByLabelText("项目描述"), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存修改" }));

    await screen.findByRole("heading", { name: "新项目名称" });
    const updateCall = fetchMock.mock.calls[1];
    expect(updateCall?.[1]?.method).toBe("PATCH");
    expect(JSON.parse(String(updateCall?.[1]?.body))).toEqual({
      name: "新项目名称",
      description: "",
    });
  });

  it("confirms soft deletion and returns to the organization project list", async () => {
    const confirmMock = vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project(),
            meta: { request_id: "req-1" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: [],
            meta: { request_id: "req-3", page: 1, page_size: 20, total: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderPage(`/projects/${projectId}`);
    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "删除项目" }));

    expect(confirmMock).toHaveBeenCalledOnce();
    expect(await screen.findByText("当前组织还没有项目")).toBeInTheDocument();
    const deleteCall = fetchMock.mock.calls[1];
    expect(deleteCall?.[0]).toContain(`/projects/${projectId}`);
    expect(deleteCall?.[1]?.method).toBe("DELETE");
  });

  it("lists deleted projects and restores them through the restore endpoint", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: [],
            meta: { request_id: "req-1", page: 1, page_size: 20, total: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: [
              project({
                status: "archived",
                deleted_at: "2026-12-05T10:00:00Z",
                deleted_previous_status: "active",
              }),
            ],
            meta: { request_id: "req-2" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: project({ status: "active", deleted_at: null }),
            meta: { request_id: "req-3" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ data: [], meta: { request_id: "req-4" } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    renderPage("/projects");
    await screen.findByText("当前组织还没有项目");
    fireEvent.click(screen.getByRole("button", { name: "已删除项目" }));

    expect(
      await screen.findByRole("heading", { name: "移动端重构" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/删除于/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "恢复项目" }));

    await waitFor(() => {
      const restoreCall = fetchMock.mock.calls.find(
        (call) => call[1]?.method === "POST",
      );
      expect(restoreCall).toBeDefined();
      expect(restoreCall?.[0]).toContain(`/projects/${projectId}/restore`);
    });
    expect(await screen.findByText("没有已删除项目")).toBeInTheDocument();
  });
});
