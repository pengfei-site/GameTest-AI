import { Component, useEffect, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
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
import { getProject, listProjects } from "./projectApi";
import {
  getRecentProjectIds,
  recordRecentProjectVisit,
} from "./recentProjects";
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
    if (activeProject?.id && activeOrganizationId) {
      recordRecentProjectVisit(activeOrganizationId, activeProject.id);
    }
  }, [activeOrganizationId, activeProject?.id]);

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
  const recentProjectIds = getRecentProjectIds(organizationId);
  const recentProjectQueries = useQueries({
    queries: recentProjectIds.map((projectId) => ({
      queryKey: ["home-recent-project", organizationId, projectId],
      queryFn: () => getProject(projectId),
      enabled: Boolean(organizationId),
      retry: false,
      staleTime: 30_000,
    })),
  });
  const recentProjects = recentProjectQueries.flatMap((query) => {
    const project = query.data?.data;
    return project?.organization_id === organizationId ? [project] : [];
  });
  const isLoadingRecentProjects = recentProjectQueries.some(
    (query) => query.isPending,
  );

  return (
    <div className="dashboard-page organization-home">
      <section className="welcome">
        <small>ORGANIZATION WORKSPACE</small>
        <h1>{activeOrganization?.name ?? "组织工作台"}</h1>
        <p>从最近访问的项目继续工作，或进入项目中心浏览当前组织的全部项目。</p>
      </section>

      <section
        className="dashboard-section"
        aria-labelledby="recent-projects-title"
      >
        <div className="dashboard-section-heading">
          <div>
            <h2 id="recent-projects-title">最近访问</h2>
            <p>
              按此浏览器中的最近访问顺序排列，仅显示当前组织内仍可访问的项目。
            </p>
          </div>
          <Link className="section-action-link" to="/projects">
            查看全部项目 →
          </Link>
        </div>

        {!organizationId ? (
          <div className="project-panel empty-state">
            <h2>尚未选择组织</h2>
            <p>请先在页面顶部选择一个组织，再查看最近访问的项目。</p>
          </div>
        ) : null}

        {organizationId && isLoadingRecentProjects ? (
          <div className="project-panel" role="status">
            正在加载最近访问的项目…
          </div>
        ) : null}

        {organizationId &&
        !isLoadingRecentProjects &&
        recentProjects.length === 0 ? (
          <div className="project-panel empty-state">
            <h2>还没有最近访问的项目</h2>
            <p>打开一个项目后，它会出现在这里，方便你下次继续工作。</p>
            <Link className="primary-button" to="/projects">
              浏览项目
            </Link>
          </div>
        ) : null}

        {organizationId && recentProjects.length > 0 ? (
          <div className="organization-project-list">
            {recentProjects.map((project) => (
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
        ) : null}
      </section>

      <section
        className="dashboard-section"
        aria-labelledby="organization-shortcuts-title"
      >
        <div className="dashboard-section-heading">
          <div>
            <h2 id="organization-shortcuts-title">常用入口</h2>
            <p>直接进入项目管理、需求、测试资产和 AI 任务工作区。</p>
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
