import { Component, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ErrorInfo, ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useNavigate,
  useLocation,
  useSearchParams,
} from "react-router-dom";
import { LoginPage } from "./LoginPage";
import { ApiError } from "./api";
import { getProject, listProjects } from "./projectApi";
import { ProjectDetailPage, ProjectsPage } from "./ProjectsPage";
import { ProjectWorkbenchPage } from "./ProjectWorkbenchPage";
import { RequirementsPage } from "./RequirementsPage";
import { TestPointCenterPage } from "./TestPointCenterPage";
import { TestCaseCenterPage } from "./TestCaseCenterPage";
import { TaskCenterPage } from "./TaskCenterPage";
import { AIConfigurationPage } from "./AIConfigurationPage";
import { useAuthStore } from "./authStore";
import { restoreSession } from "./api";
import { getAccessToken } from "./authToken";
import {
  getCurrentUser,
  getOrganizationPermissions,
  listMyOrganizations,
  logout,
} from "./identity";
import { useTheme, useThemeStore } from "./theme";
import type { ThemeMode } from "./theme";

function ThemeRoot({ children }: { children: ReactNode }) {
  useTheme();
  return children;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const token = useAuthStore((state) => state.accessToken);
  return token ? children : <Navigate to="/login" replace />;
}

function AuthBootstrap() {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let active = true;
    async function initialize() {
      queryClient.removeQueries({ queryKey: ["organization-permissions"] });
      try {
        if (await restoreSession()) {
          const token = getAccessToken();
          if (token) useAuthStore.getState().setAccessToken(token);
          const [user, organizations] = await Promise.all([
            getCurrentUser(),
            listMyOrganizations(),
          ]);
          if (active) {
            useAuthStore.getState().setIdentity(user.data, organizations.data);
          }
        } else {
          useAuthStore.getState().clear();
        }
      } catch {
        useAuthStore.getState().clear();
      } finally {
        if (active) setReady(true);
      }
    }
    void initialize();
    return () => {
      active = false;
    };
  }, []);

  if (!ready) {
    return (
      <main className="empty" aria-live="polite">
        <p>正在恢复登录状态…</p>
      </main>
    );
  }

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Shell />
          </RequireAuth>
        }
      >
        <Route index element={<Home />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route
          path="projects/:projectId/workbench"
          element={<ProjectWorkbenchPage />}
        />
        <Route path="projects/:projectId" element={<ProjectDetailPage />} />
        <Route path="requirements" element={<RequirementsPage />} />
        <Route path="test-points" element={<TestPointCenterPage />} />
        <Route path="test-cases" element={<TestCaseCenterPage />} />
        <Route path="tasks" element={<TaskCenterPage />} />
        <Route path="ai-configuration" element={<AIConfigurationPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function getPageTitle(pathname: string) {
  if (/^\/projects\/[^/]+\/workbench\/?$/.test(pathname)) {
    return "项目工作台";
  }
  if (pathname.startsWith("/projects/")) return "项目详情";
  if (pathname.startsWith("/projects")) return "项目中心";
  if (pathname.startsWith("/requirements")) return "需求中心";
  if (pathname.startsWith("/test-points")) return "测试点中心";
  if (pathname.startsWith("/test-cases")) return "测试用例中心";
  if (pathname.startsWith("/tasks")) return "AI 任务中心";
  if (pathname.startsWith("/ai-configuration")) return "AI 配置中心";
  return "工作台";
}

function Shell() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try {
      return (
        window.localStorage.getItem("gametest-sidebar-collapsed") === "true"
      );
    } catch {
      return false;
    }
  });
  const routeProjectMatch = location.pathname.match(/^\/projects\/([^/]+)/);
  const projectId =
    routeProjectMatch?.[1] ?? searchParams.get("projectId") ?? "";
  const mode = useThemeStore((s) => s.mode);
  const setMode = useThemeStore((s) => s.setMode);
  const user = useAuthStore((s) => s.user);
  const organizations = useAuthStore((s) => s.organizations);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  const permissionsQuery = useQuery({
    queryKey: ["organization-permissions", activeOrganizationId, user?.id],
    queryFn: () => getOrganizationPermissions(activeOrganizationId!),
    enabled: Boolean(activeOrganizationId),
    retry: false,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const canReadAIConfiguration =
    permissionsQuery.isSuccess &&
    !permissionsQuery.isFetching &&
    (permissionsQuery.data?.data.permission_codes.includes("ai_config.read") ??
      false);
  const selectOrganization = useAuthStore((s) => s.selectOrganization);
  const clearAuth = useAuthStore((s) => s.clear);

  const pageTitle = getPageTitle(location.pathname);
  const organizationProjectsQuery = useQuery({
    queryKey: ["shell-project-switcher", activeOrganizationId],
    queryFn: () => listProjects(activeOrganizationId!, 1, 100),
    enabled: Boolean(activeOrganizationId),
    retry: false,
    staleTime: 30_000,
  });
  const switchableProjects = organizationProjectsQuery.data?.data ?? [];
  const projectContextQuery = useQuery({
    queryKey: ["shell-project-context", activeOrganizationId, projectId],
    queryFn: () => getProject(projectId),
    enabled: Boolean(activeOrganizationId && projectId),
    retry: false,
  });
  const activeProject =
    projectContextQuery.data?.data.organization_id === activeOrganizationId
      ? projectContextQuery.data.data
      : null;
  const isProjectWorkbenchRoute = /^\/projects\/[^/]+\/workbench\/?$/.test(
    location.pathname,
  );
  const breadcrumbItems = activeProject
    ? [
        { label: "工作台", to: "/" },
        {
          label: activeProject.name,
          to: `/projects/${activeProject.id}/workbench`,
        },
        { label: isProjectWorkbenchRoute ? "项目概况" : pageTitle },
      ]
    : location.pathname.startsWith("/projects/")
      ? [
          { label: "工作台", to: "/" },
          { label: "项目中心", to: "/projects" },
          { label: pageTitle },
        ]
      : location.pathname === "/"
        ? [{ label: "工作台" }]
        : [{ label: "工作台", to: "/" }, { label: pageTitle }];

  useEffect(() => {
    setMobileNavOpen(false);
  }, [location.pathname, location.search]);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        "gametest-sidebar-collapsed",
        String(sidebarCollapsed),
      );
    } catch {
      // Keep the preference for this session when storage is unavailable.
    }
  }, [sidebarCollapsed]);

  function handleOrganizationChange(nextOrganizationId: string) {
    if (nextOrganizationId === activeOrganizationId) return;
    selectOrganization(nextOrganizationId || null);
    setMobileNavOpen(false);
    navigate("/", { replace: true });
  }

  function handleProjectChange(nextProjectId: string) {
    navigate(nextProjectId ? `/projects/${nextProjectId}/workbench` : "/");
    setMobileNavOpen(false);
  }

  async function handleLogout() {
    try {
      await logout();
    } catch {
      // Clear local credentials even when the remote session is already invalid.
    } finally {
      queryClient.removeQueries({ queryKey: ["organization-permissions"] });
      clearAuth();
      navigate("/login", { replace: true });
    }
  }

  return (
    <div
      className={`frame${sidebarCollapsed ? " sidebar-collapsed" : ""}${mobileNavOpen ? " mobile-nav-open" : ""}`}
    >
      {mobileNavOpen ? (
        <button
          type="button"
          className="mobile-nav-backdrop"
          aria-label="关闭导航菜单"
          onClick={() => setMobileNavOpen(false)}
        />
      ) : null}
      <aside className="sidebar" aria-label="主导航">
        <div className="sidebar-brand">
          <div className="logo" aria-hidden="true">
            GT
          </div>
          <strong>GameTest AI</strong>
          <small>AI 驱动的智能游戏测试平台</small>
        </div>
        <button
          type="button"
          className="mobile-nav-close"
          aria-label="关闭导航菜单"
          onClick={() => setMobileNavOpen(false)}
        >
          ×
        </button>
        <button
          type="button"
          className="sidebar-collapse-button"
          aria-label={sidebarCollapsed ? "展开侧边栏" : "收起侧边栏"}
          aria-expanded={!sidebarCollapsed}
          onClick={() => setSidebarCollapsed((value) => !value)}
        >
          <span aria-hidden="true">{sidebarCollapsed ? "»" : "«"}</span>
          <span className="sidebar-collapse-label">
            {sidebarCollapsed ? "展开导航" : "收起导航"}
          </span>
        </button>
        <nav aria-label="工作区导航" onClick={() => setMobileNavOpen(false)}>
          <div className="sidebar-nav-caption">工作空间</div>
          <NavLink to="/" end>
            <span aria-hidden="true">⌂</span> 工作台
          </NavLink>
          <NavLink to="/projects" end>
            <span aria-hidden="true">▤</span>
            <span className="sidebar-link-label">项目中心</span>
          </NavLink>
          {activeProject ? (
            <>
              <div className="sidebar-nav-caption">当前项目</div>
              <div className="sidebar-project-name" title={activeProject.name}>
                {activeProject.name}
              </div>
              <NavLink to={`/projects/${projectId}/workbench`} end>
                <span aria-hidden="true">⌂</span>
                <span className="sidebar-link-label">项目概况</span>
              </NavLink>
              <NavLink to={`/requirements?projectId=${projectId}`}>
                <span aria-hidden="true">▧</span>
                <span className="sidebar-link-label">需求管理</span>
              </NavLink>
              <NavLink to={`/test-points?projectId=${projectId}`}>
                <span aria-hidden="true">◎</span>
                <span className="sidebar-link-label">测试点管理</span>
              </NavLink>
              <NavLink to={`/test-cases?projectId=${projectId}`}>
                <span aria-hidden="true">☷</span>
                <span className="sidebar-link-label">测试用例管理</span>
              </NavLink>
              <NavLink to={`/tasks?projectId=${projectId}`}>
                <span aria-hidden="true">✧</span>
                <span className="sidebar-link-label">AI 任务中心</span>
              </NavLink>
            </>
          ) : (
            <>
              <div className="sidebar-nav-caption">业务中心</div>
              <NavLink to="/requirements">
                <span aria-hidden="true">▧</span>
                <span className="sidebar-link-label">需求中心</span>
              </NavLink>
              <NavLink to="/test-points">
                <span aria-hidden="true">◎</span>
                <span className="sidebar-link-label">测试点中心</span>
              </NavLink>
              <NavLink to="/test-cases">
                <span aria-hidden="true">☷</span>
                <span className="sidebar-link-label">测试用例中心</span>
              </NavLink>
              <NavLink to="/tasks">
                <span aria-hidden="true">✧</span>
                <span className="sidebar-link-label">AI 任务中心</span>
              </NavLink>
            </>
          )}
          {canReadAIConfiguration ? (
            <NavLink to="/ai-configuration">
              <span aria-hidden="true">⚙</span>
              <span className="sidebar-link-label">AI 配置中心</span>
            </NavLink>
          ) : null}
        </nav>
        <footer>GameTest AI · V2.0.0</footer>
      </aside>
      <div className="main">
        <header>
          <button
            type="button"
            className="mobile-nav-toggle"
            aria-label="打开导航菜单"
            aria-expanded={mobileNavOpen}
            onClick={() => setMobileNavOpen(true)}
          >
            ☰
          </button>
          <div className="global-header-title">
            <small>GAME TESTING PLATFORM</small>
            <strong>{pageTitle}</strong>
            {activeProject ? (
              <span className="global-project-context" aria-label="当前项目">
                <span aria-hidden="true">/</span> {activeProject.name}
              </span>
            ) : null}
          </div>
          <div className="account-controls">
            <label>
              当前组织
              <select
                aria-label="当前组织"
                value={activeOrganizationId ?? ""}
                onChange={(event) =>
                  handleOrganizationChange(event.target.value)
                }
              >
                {organizations.length === 0 && (
                  <option value="">暂无可用组织</option>
                )}
                {organizations.map((organization) => (
                  <option key={organization.id} value={organization.id}>
                    {organization.name}
                  </option>
                ))}
              </select>
            </label>
            {activeOrganizationId ? (
              <label className="project-switcher-label">
                当前项目
                <select
                  aria-label="当前项目"
                  value={activeProject?.id ?? ""}
                  onChange={(event) => handleProjectChange(event.target.value)}
                  disabled={
                    organizationProjectsQuery.isPending ||
                    organizationProjectsQuery.isError
                  }
                >
                  <option value="">选择项目</option>
                  {activeProject &&
                  !switchableProjects.some(
                    (project) => project.id === activeProject.id,
                  ) ? (
                    <option value={activeProject.id}>
                      {activeProject.name}
                    </option>
                  ) : null}
                  {switchableProjects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <span className="account-email">{user?.email}</span>
            <label>
              主题
              <select
                aria-label="界面主题"
                value={mode}
                onChange={(event) => setMode(event.target.value as ThemeMode)}
              >
                <option value="system">跟随系统</option>
                <option value="light">浅色</option>
                <option value="dark">深色</option>
              </select>
            </label>
            <button
              type="button"
              className="logout-button"
              onClick={handleLogout}
            >
              退出登录
            </button>
          </div>
        </header>
        <main>
          {location.pathname !== "/" ? (
            <nav className="page-context" aria-label="面包屑导航">
              <ol>
                {breadcrumbItems.map((item, index) => (
                  <li key={`${item.label}-${index}`}>
                    {item.to && index !== breadcrumbItems.length - 1 ? (
                      <NavLink to={item.to}>{item.label}</NavLink>
                    ) : (
                      <span
                        aria-current={
                          index === breadcrumbItems.length - 1
                            ? "page"
                            : undefined
                        }
                      >
                        {item.label}
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </nav>
          ) : null}
          {/* Organization changes remount the entire business page subtree.
              QueryClient caches stay scoped by their existing organization/project keys. */}
          <Outlet key={activeOrganizationId ?? "no-organization"} />
        </main>
      </div>
    </div>
  );
}

function Home() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const organizations = useAuthStore((state) => state.organizations);
  const activeOrganization = organizations.find(
    (organization) => organization.id === organizationId,
  );
  const [pageState, setPageState] = useState({
    organizationId,
    page: 1,
  });
  const page = pageState.organizationId === organizationId ? pageState.page : 1;
  const pageSize = 20;
  const projectsQuery = useQuery({
    queryKey: ["organization-home-projects", organizationId, page],
    queryFn: () => listProjects(organizationId!, page, pageSize),
    enabled: Boolean(organizationId),
  });
  const projects = projectsQuery.data?.data ?? [];
  const total = projectsQuery.data?.meta.total ?? 0;
  const responsePageSize = projectsQuery.data?.meta.page_size ?? pageSize;
  const pageCount = Math.max(1, Math.ceil(total / responsePageSize));
  const isForbidden =
    projectsQuery.error instanceof ApiError &&
    projectsQuery.error.status === 403;

  useEffect(() => {
    setPageState({ organizationId, page: 1 });
  }, [organizationId]);

  return (
    <div className="dashboard-page organization-home">
      <section className="welcome">
        <small>ORGANIZATION WORKSPACE</small>
        <h1>{activeOrganization?.name ?? "组织工作台"}</h1>
        <p>查看当前组织可访问的项目，并从这里进入现有业务中心。</p>
      </section>

      <section
        className="dashboard-section"
        aria-labelledby="organization-projects-title"
      >
        <div className="dashboard-section-heading">
          <div>
            <h2 id="organization-projects-title">组织项目</h2>
            <p>项目数据来自当前组织的项目列表。</p>
          </div>
        </div>

        {!organizationId ? (
          <div className="project-panel empty-state">
            <h2>尚未选择组织</h2>
            <p>请先在页面顶部选择一个组织，再查看组织项目。</p>
          </div>
        ) : null}

        {organizationId && projectsQuery.isPending ? (
          <div className="project-panel" role="status">
            正在加载组织项目…
          </div>
        ) : null}

        {organizationId && projectsQuery.isError ? (
          <div className="project-panel error-state" role="alert">
            <h2>{isForbidden ? "无权查看组织项目" : "组织项目加载失败"}</h2>
            <p>
              {isForbidden
                ? "当前账号没有查看此组织项目列表的权限。"
                : projectsQuery.error instanceof Error
                  ? projectsQuery.error.message
                  : "请求失败，请稍后重试。"}
            </p>
            <button
              type="button"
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
            <p>可以前往项目中心创建项目，开始组织需求与测试工作。</p>
          </div>
        ) : null}

        {organizationId && projectsQuery.isSuccess && projects.length > 0 ? (
          <>
            <div className="organization-project-list">
              {projects.map((project) => (
                <Link
                  className="organization-project-card"
                  to={`/projects/${project.id}/workbench`}
                  key={project.id}
                >
                  <div className="organization-project-card-top">
                    <span className="project-key">{project.key}</span>
                    <span className={`project-status ${project.status}`}>
                      {project.status === "active" ? "进行中" : "已归档"}
                    </span>
                  </div>
                  <h3>{project.name}</h3>
                  <p>{project.description || "暂无项目描述"}</p>
                </Link>
              ))}
            </div>
            <div className="pagination" aria-label="组织项目分页">
              <span>
                共 {total} 个项目 · 第 {page} / {pageCount} 页
              </span>
              <div>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={page <= 1}
                  onClick={() =>
                    setPageState({ organizationId, page: page - 1 })
                  }
                >
                  上一页
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={page >= pageCount}
                  onClick={() =>
                    setPageState({ organizationId, page: page + 1 })
                  }
                >
                  下一页
                </button>
              </div>
            </div>
          </>
        ) : null}
      </section>

      <section
        className="dashboard-section"
        aria-labelledby="organization-shortcuts-title"
      >
        <div className="dashboard-section-heading">
          <div>
            <h2 id="organization-shortcuts-title">业务中心快捷入口</h2>
            <p>继续使用现有业务中心处理需求、测试资产和 AI 任务。</p>
          </div>
        </div>
        <nav className="workflow-grid" aria-label="业务中心快捷入口">
          <Link className="workflow-card" to="/projects">
            <span className="workflow-card-icon" aria-hidden="true">
              ▤
            </span>
            <span className="workflow-card-copy">
              <strong>项目中心</strong>
              <small>创建、管理和归档当前组织的项目。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              →
            </span>
          </Link>
          <Link className="workflow-card" to="/requirements">
            <span className="workflow-card-icon" aria-hidden="true">
              ▧
            </span>
            <span className="workflow-card-copy">
              <strong>需求中心</strong>
              <small>管理需求文档、版本、分析与确认。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              →
            </span>
          </Link>
          <Link className="workflow-card" to="/test-points">
            <span className="workflow-card-icon" aria-hidden="true">
              ◎
            </span>
            <span className="workflow-card-copy">
              <strong>测试点中心</strong>
              <small>查看测试点资产、生成批次和版本。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              →
            </span>
          </Link>
          <Link className="workflow-card" to="/test-cases">
            <span className="workflow-card-icon" aria-hidden="true">
              ☷
            </span>
            <span className="workflow-card-copy">
              <strong>测试用例中心</strong>
              <small>查看测试用例批次、用例和版本。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              →
            </span>
          </Link>
          <Link className="workflow-card" to="/tasks">
            <span className="workflow-card-icon" aria-hidden="true">
              ✧
            </span>
            <span className="workflow-card-copy">
              <strong>AI 任务中心</strong>
              <small>查看任务状态、事件和业务结果入口。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              →
            </span>
          </Link>
        </nav>
      </section>
    </div>
  );
}

function NotFound() {
  return (
    <section className="empty">
      <b>404</b>
      <h1>没有找到这个页面</h1>
      <p>地址可能已变更，或该功能尚未开放。</p>
      <Link to="/">返回工作台</Link>
    </section>
  );
}

class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Application rendering error", error, info.componentStack);
  }

  render() {
    return this.state.failed ? (
      <main role="alert" className="empty">
        <h1>页面暂时无法显示</h1>
        <p>应用遇到意外错误，请刷新页面后重试。</p>
        <button onClick={() => location.reload()}>重新加载</button>
      </main>
    ) : (
      this.props.children
    );
  }
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 30000 },
  },
});

export function App() {
  return (
    <Boundary>
      <QueryClientProvider client={queryClient}>
        <ThemeRoot>
          <BrowserRouter>
            <AuthBootstrap />
          </BrowserRouter>
        </ThemeRoot>
      </QueryClientProvider>
    </Boundary>
  );
}
