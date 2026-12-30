import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { useAuthStore } from "./authStore";
import { setAccessToken } from "./authToken";
import { getProject, listProjects } from "./projectApi";
import { getOrganizationPermissions, listMyOrganizations } from "./identity";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  restoreSession: vi.fn(async () => {
    setAccessToken("test-access-token");
    return true;
  }),
}));

vi.mock("./projectApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./projectApi")>()),
  getProject: vi.fn(),
  listProjects: vi.fn(),
}));

vi.mock("./identity", () => ({
  getCurrentUser: vi.fn().mockResolvedValue({
    data: {
      id: "user-1",
      email: "tester@example.com",
      display_name: "Tester",
    },
  }),
  getOrganizationPermissions: vi.fn(),
  listMyOrganizations: vi.fn().mockResolvedValue({
    data: [],
    meta: { request_id: "request-empty" },
  }),
  logout: vi.fn(),
}));

beforeEach(() => {
  setAccessToken("test-access-token");
  useAuthStore.getState().setAccessToken("test-access-token");
  vi.mocked(getProject).mockReset();
  vi.mocked(listProjects).mockReset();
  vi.mocked(listMyOrganizations).mockReset();
  vi.mocked(getOrganizationPermissions).mockReset();
  vi.mocked(getOrganizationPermissions).mockImplementation(
    async (organizationId) => ({
      data: {
        organization_id: organizationId,
        role_code: "member",
        permission_codes: [],
      },
      meta: { request_id: `request-permissions-${organizationId}` },
    }),
  );
  vi.mocked(listMyOrganizations).mockResolvedValue({
    data: [],
    meta: { request_id: "request-empty" },
  });
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [],
    );
});

afterEach(() => {
  cleanup();
  useAuthStore.getState().clear();
  setAccessToken(null);
  document.documentElement.removeAttribute("data-theme");
});

describe("application shell", () => {
  it("collapses the sidebar and persists the user's preference", async () => {
    window.localStorage.removeItem("gametest-sidebar-collapsed");
    window.history.pushState({}, "", "/");
    render(<App />);

    const collapseButton = await screen.findByRole("button", {
      name: "收起侧边栏",
    });
    fireEvent.click(collapseButton);

    expect(screen.getByRole("button", { name: "展开侧边栏" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(window.localStorage.getItem("gametest-sidebar-collapsed")).toBe(
      "true",
    );
    const workspaceNav = screen.getByRole("navigation", { name: "工作区导航" });
    expect(
      within(workspaceNav).getByRole("link", { name: /项目中心/ }),
    ).toBeInTheDocument();
  });

  it("switches projects from the global header", async () => {
    const org = {
      id: "shell-project-org",
      name: "项目组织",
      slug: "shell-project-org",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const projects = ["project-current", "project-next"].map((id) => ({
      id,
      organization_id: org.id,
      name: id === "project-current" ? "当前项目" : "目标项目",
      key: id.toUpperCase(),
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    }));
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [org],
      meta: { request_id: "request-shell-org" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: projects,
      meta: {
        request_id: "request-shell-projects",
        page: 1,
        page_size: 100,
        total: 2,
      },
    });
    useAuthStore
      .getState()
      .setIdentity(
        { id: "user-1", email: "tester@example.com", display_name: "Tester" },
        [org],
      );
    window.history.pushState({}, "", "/");
    render(<App />);
    const projectSelector = await screen.findByRole("combobox", {
      name: "当前项目",
    });
    await screen.findByRole("option", { name: "目标项目" });
    await vi.waitFor(() => expect(projectSelector).toBeEnabled());
    fireEvent.change(projectSelector, { target: { value: "project-next" } });
    await vi.waitFor(() =>
      expect(window.location.pathname).toBe("/projects/project-next/workbench"),
    );
  });

  it("returns to the workspace when changing organization from a project route", async () => {
    const orgA = {
      id: "shell-org-a",
      name: "组织 A",
      slug: "shell-org-a",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const orgB = {
      id: "shell-org-b",
      name: "组织 B",
      slug: "shell-org-b",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [orgA, orgB],
      meta: { request_id: "request-shell-orgs" },
    });
    useAuthStore
      .getState()
      .setIdentity(
        { id: "user-1", email: "tester@example.com", display_name: "Tester" },
        [orgA, orgB],
      );
    window.history.pushState({}, "", "/projects/foreign-project/workbench");
    render(<App />);
    fireEvent.change(
      await screen.findByRole("combobox", { name: "当前组织" }),
      { target: { value: orgB.id } },
    );
    await vi.waitFor(() => expect(window.location.pathname).toBe("/"));
    expect(useAuthStore.getState().activeOrganizationId).toBe(orgB.id);
  });

  it("hides AI config navigation after switching organizations", async () => {
    const orgA = {
      id: "permission-org-a",
      name: "有配置权限的组织",
      slug: "permission-org-a",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const orgB = {
      id: "permission-org-b",
      name: "无配置权限的组织",
      slug: "permission-org-b",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [orgA, orgB],
      meta: { request_id: "request-permission-organizations" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [],
      meta: {
        request_id: "request-empty-projects",
        page: 1,
        page_size: 20,
        total: 0,
      },
    });
    vi.mocked(getOrganizationPermissions).mockImplementation(
      async (organizationId) => ({
        data: {
          organization_id: organizationId,
          role_code: "member",
          permission_codes:
            organizationId === orgA.id ? ["ai_config.read"] : [],
        },
        meta: { request_id: `request-permissions-${organizationId}` },
      }),
    );
    window.history.pushState({}, "", "/");
    render(<App />);

    expect(
      await screen.findByRole("link", { name: /AI 配置中心/ }),
    ).toBeInTheDocument();

    fireEvent.change(
      await screen.findByRole("combobox", { name: "当前组织" }),
      { target: { value: orgB.id } },
    );

    await vi.waitFor(() => {
      expect(
        screen.queryByRole("link", { name: /AI 配置中心/ }),
      ).not.toBeInTheDocument();
    });
    expect(getOrganizationPermissions).toHaveBeenCalledWith(orgB.id);
  });

  it("shows the organization-required state without requesting projects", async () => {
    /** 无当前组织时显示提示，并确认不会请求项目列表。 */
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "尚未选择组织" }),
    ).toBeInTheDocument();
    expect(listProjects).not.toHaveBeenCalled();
    const shortcuts = screen.getByRole("navigation", {
      name: "业务中心快捷入口",
    });
    expect(
      within(shortcuts).getByRole("link", { name: /项目中心/ }),
    ).toHaveAttribute("href", "/projects");
    expect(
      within(shortcuts).getByRole("link", { name: /需求中心/ }),
    ).toHaveAttribute("href", "/requirements");
    expect(
      within(shortcuts).getByRole("link", { name: /测试点中心/ }),
    ).toHaveAttribute("href", "/test-points");
    expect(
      within(shortcuts).getByRole("link", { name: /测试用例中心/ }),
    ).toHaveAttribute("href", "/test-cases");
    expect(
      within(shortcuts).getByRole("link", { name: /AI 任务中心/ }),
    ).toHaveAttribute("href", "/tasks");
  });

  it("loads the current organization's projects and uses the server total", async () => {
    /** 当前组织项目按分页 API 读取，并使用服务端 total 展示总页数。 */
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [
        {
          id: "org-home-1",
          name: "测试组织",
          slug: "test-org",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
      meta: { request_id: "request-organization" },
    });
    vi.mocked(listProjects).mockResolvedValue({
      data: [
        {
          id: "project-1",
          organization_id: "org-home-1",
          name: "冒险项目",
          key: "ADVENTURE",
          description: "项目描述",
          status: "active",
          created_by: "user-1",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          deleted_at: null,
          deleted_previous_status: null,
        },
      ],
      meta: { request_id: "request-1", page: 1, page_size: 20, total: 41 },
    });
    useAuthStore
      .getState()
      .setIdentity(
        { id: "user-1", email: "tester@example.com", display_name: "Tester" },
        [
          {
            id: "org-home-1",
            name: "测试组织",
            slug: "test-org",
            status: "active",
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      );
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "测试组织" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "冒险项目" }),
    ).toBeInTheDocument();
    expect(screen.getByText("共 41 个项目 · 第 1 / 3 页")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /冒险项目/ })).toHaveAttribute(
      "href",
      "/projects/project-1/workbench",
    );
    expect(listProjects).toHaveBeenCalledWith("org-home-1", 1, 20);
  });

  it("keeps the selected organization visible when an older project request resolves late", async () => {
    /** 验证组织切换后旧组织迟到的项目列表响应不会覆盖当前组织首页。 */
    const orgA = {
      id: "org-switch-race-a",
      name: "组织 A",
      slug: "org-switch-race-a",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const orgB = {
      id: "org-switch-race-b",
      name: "组织 B",
      slug: "org-switch-race-b",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    let resolveOrgA!: (value: Awaited<ReturnType<typeof listProjects>>) => void;
    const orgAProjects = new Promise<Awaited<ReturnType<typeof listProjects>>>(
      (resolve) => {
        resolveOrgA = resolve;
      },
    );
    const projectFor = (organizationId: string, id: string, name: string) => ({
      id,
      organization_id: organizationId,
      name,
      key: id.toUpperCase(),
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    });
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [orgA, orgB],
      meta: { request_id: "request-organizations" },
    });
    vi.mocked(listProjects).mockImplementation((organizationId) => {
      if (organizationId === orgA.id) return orgAProjects;
      return Promise.resolve({
        data: [projectFor(orgB.id, "project-org-b", "组织 B 项目")],
        meta: { request_id: "request-org-b", page: 1, page_size: 20, total: 1 },
      });
    });
    window.history.pushState({}, "", "/");
    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "组织 A" }),
    ).toBeInTheDocument();
    await vi.waitFor(() => {
      expect(listProjects).toHaveBeenCalledWith(orgA.id, 1, 20);
    });
    fireEvent.change(
      await screen.findByRole("combobox", { name: "当前组织" }),
      {
        target: { value: orgB.id },
      },
    );
    expect(
      await screen.findByRole("heading", { name: "组织 B 项目" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "组织 B" })).toBeInTheDocument();

    resolveOrgA({
      data: [projectFor(orgA.id, "project-org-a", "组织 A 迟到项目")],
      meta: { request_id: "request-org-a", page: 1, page_size: 20, total: 1 },
    });
    await Promise.resolve();
    expect(
      screen.getByRole("heading", { name: "组织 B 项目" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "组织 A 迟到项目" }),
    ).not.toBeInTheDocument();
  });

  it("distinguishes a forbidden project list from an empty project list", async () => {
    /** 项目列表返回 403 时显示无权限状态，而不是误报为空项目列表。 */
    const { ApiError } = await import("./api");
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [
        {
          id: "org-forbidden",
          name: "受限组织",
          slug: "restricted",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
      meta: { request_id: "request-organization" },
    });
    vi.mocked(listProjects).mockRejectedValue(
      new ApiError("Forbidden", 403, "forbidden"),
    );
    useAuthStore
      .getState()
      .setIdentity(
        { id: "user-1", email: "tester@example.com", display_name: "Tester" },
        [
          {
            id: "org-forbidden",
            name: "受限组织",
            slug: "restricted",
            status: "active",
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      );
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole(
        "heading",
        { name: "无权查看组织项目" },
        { timeout: 3000 },
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "当前组织还没有项目" }),
    ).not.toBeInTheDocument();
  });

  it("keeps project context in deep links and marks the matching navigation item", async () => {
    const org = {
      id: "deep-link-org",
      name: "深链组织",
      slug: "deep-link-org",
      status: "active" as const,
      created_at: "2026-01-01T00:00:00Z",
    };
    const project = {
      id: "deep-link-project",
      organization_id: org.id,
      name: "深链项目",
      key: "DEEP",
      description: null,
      status: "active" as const,
      created_by: "user-1",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      deleted_at: null,
      deleted_previous_status: null,
    };
    vi.mocked(listMyOrganizations).mockResolvedValue({
      data: [org],
      meta: { request_id: "deep-link-orgs" },
    });
    vi.mocked(getProject).mockResolvedValue({
      data: project,
      meta: { request_id: "deep-link-project" },
    });
    useAuthStore
      .getState()
      .setIdentity(
        { id: "user-1", email: "tester@example.com", display_name: "Tester" },
        [org],
      );
    window.history.pushState(
      {},
      "",
      "/requirements?projectId=deep-link-project",
    );
    render(<App />);
    const requirementsLink = await screen.findByRole("link", {
      name: /需求管理/,
    });
    expect(requirementsLink).toHaveAttribute("aria-current", "page");
    expect(requirementsLink).toHaveAttribute(
      "href",
      "/requirements?projectId=deep-link-project",
    );
    expect(
      await screen.findByRole("link", { name: "深链项目" }),
    ).toHaveAttribute("href", "/projects/deep-link-project/workbench");
    fireEvent.click(screen.getByRole("link", { name: /测试点管理/ }));
    await vi.waitFor(() => {
      expect(window.location.pathname).toBe("/test-points");
      expect(window.location.search).toBe("?projectId=deep-link-project");
    });
    expect(screen.getByRole("link", { name: /测试点管理/ })).toHaveAttribute(
      "aria-current",
      "page",
    );

    window.history.back();
    await vi.waitFor(() => {
      expect(window.location.pathname).toBe("/requirements");
      expect(window.location.search).toBe("?projectId=deep-link-project");
    });
    expect(screen.getByRole("link", { name: /需求管理/ })).toHaveAttribute(
      "aria-current",
      "page",
    );

    window.history.forward();
    await vi.waitFor(() => {
      expect(window.location.pathname).toBe("/test-points");
      expect(window.location.search).toBe("?projectId=deep-link-project");
    });
    expect(screen.getByRole("link", { name: /测试点管理/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("does not mark the project center active on a nested project route", async () => {
    window.history.pushState({}, "", "/projects/nested-project/workbench");
    render(<App />);
    await screen.findByRole("heading", { name: "尚未选择组织" });
    const workspaceNav = screen.getByRole("navigation", { name: "工作区导航" });
    expect(
      within(workspaceNav).getByRole("link", { name: /项目中心/ }),
    ).not.toHaveAttribute("aria-current", "page");
  });

  it("opens the test point center from its route and navigation", async () => {
    window.history.pushState({}, "", "/test-points");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "测试点中心" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /测试点中心/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText(/尚未选择组织/)).toBeInTheDocument();
  });

  it("opens the test case center from its route and navigation", async () => {
    window.history.pushState({}, "", "/test-cases");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "测试用例中心" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /测试用例中心/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText(/尚未选择组织/)).toBeInTheDocument();
  });

  it("opens the project workbench route and uses its page title", async () => {
    window.history.pushState({}, "", "/projects/project-route/workbench");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "尚未选择组织" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("项目工作台")).toHaveLength(2);
  });

  it("preserves the legacy project detail route", async () => {
    window.history.pushState({}, "", "/projects/project-route");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "尚未选择组织" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("项目详情")).toHaveLength(2);
  });

  it("provides route fallback", async () => {
    window.history.pushState({}, "", "/not-found");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "没有找到这个页面" }),
    ).toBeInTheDocument();
  });

  it("applies selected theme mode", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    fireEvent.change(
      await screen.findByRole("combobox", { name: "界面主题" }),
      { target: { value: "dark" } },
    );
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });
});
