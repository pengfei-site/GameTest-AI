import { Component, useEffect, useState } from "react";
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
} from "react-router-dom";
import { LoginPage } from "./LoginPage";
import { ProjectDetailPage, ProjectsPage } from "./ProjectsPage";
import { RequirementsPage } from "./RequirementsPage";
import { TestPointsPage } from "./TestPointsPage";
import { useAuthStore } from "./authStore";
import { restoreSession } from "./api";
import { getAccessToken } from "./authToken";
import { getCurrentUser, listMyOrganizations, logout } from "./identity";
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
        <Route path="projects/:projectId" element={<ProjectDetailPage />} />
        <Route path="requirements" element={<RequirementsPage />} />
        <Route path="test-points" element={<TestPointsPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function getPageTitle(pathname: string) {
  if (pathname.startsWith("/projects/")) return "项目详情";
  if (pathname.startsWith("/projects")) return "项目中心";
  if (pathname.startsWith("/requirements")) return "需求中心";
  if (pathname.startsWith("/test-points")) return "测试点中心";
  return "工作台";
}

function Shell() {
  const navigate = useNavigate();
  const location = useLocation();
  const mode = useThemeStore((s) => s.mode);
  const setMode = useThemeStore((s) => s.setMode);
  const user = useAuthStore((s) => s.user);
  const organizations = useAuthStore((s) => s.organizations);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  const selectOrganization = useAuthStore((s) => s.selectOrganization);
  const clearAuth = useAuthStore((s) => s.clear);

  const pageTitle = getPageTitle(location.pathname);

  async function handleLogout() {
    try {
      await logout();
    } catch {
      // Clear local credentials even when the remote session is already invalid.
    } finally {
      clearAuth();
      navigate("/login", { replace: true });
    }
  }

  return (
    <div className="frame">
      <aside className="sidebar" aria-label="主导航">
        <div className="sidebar-brand">
          <div className="logo" aria-hidden="true">
            GT
          </div>
          <strong>GameTest AI</strong>
          <small>AI 驱动的智能游戏测试平台</small>
        </div>
        <nav aria-label="工作区导航">
          <div className="sidebar-nav-caption">工作空间</div>
          <NavLink to="/" end>
            <span aria-hidden="true">⌂</span> 工作台
          </NavLink>
          <NavLink to="/projects">
            <span aria-hidden="true">▤</span> 项目中心
          </NavLink>
          <NavLink to="/requirements">
            <span aria-hidden="true">▧</span> 需求中心
          </NavLink>
          <div className="sidebar-nav-caption">测试资产</div>
          <NavLink to="/test-points">
            <span aria-hidden="true">◎</span> 测试点中心
          </NavLink>
          <span aria-disabled="true">
            <span>☷ 测试用例中心</span>
            <small>建设中</small>
          </span>
          <span aria-disabled="true">
            <span>✧ AI 任务中心</span>
            <small>建设中</small>
          </span>
        </nav>
        <footer>GameTest AI · V2.0.0</footer>
      </aside>
      <div className="main">
        <header>
          <div>
            <small>GAME TESTING PLATFORM</small>
            <strong>{pageTitle}</strong>
          </div>
          <div className="account-controls">
            <label>
              当前组织
              <select
                aria-label="当前组织"
                value={activeOrganizationId ?? ""}
                onChange={(event) =>
                  selectOrganization(event.target.value || null)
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
            <div className="page-context" aria-label="页面位置">
              <span>工作空间</span>
              <span>{pageTitle}</span>
            </div>
          ) : null}
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Home() {
  return (
    <div className="dashboard-page">
      <section className="welcome">
        <small>YOUR QUALITY WORKSPACE</small>
        <h1>让测试工作更清晰、更可靠。</h1>
        <p>
          从项目管理、需求理解到测试资产沉淀，逐步构建可追溯的 AI
          游戏测试工作流。
        </p>
        <div className="status">
          <i />
          基础工作区已就绪 · 业务能力按模块逐步开放
        </div>
      </section>

      <section className="dashboard-section" aria-labelledby="workflow-title">
        <div className="dashboard-section-heading">
          <div>
            <h2 id="workflow-title">核心工作流程</h2>
            <p>从项目开始，逐步建立需求与测试资产之间的关联。</p>
          </div>
        </div>
        <div className="workflow-grid">
          <Link className="workflow-card" to="/projects">
            <span className="workflow-card-icon" aria-hidden="true">
              ▤
            </span>
            <span className="workflow-card-copy">
              <strong>项目中心</strong>
              <small>创建和管理项目，维护项目状态与基本信息。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              ›
            </span>
          </Link>
          <Link className="workflow-card" to="/requirements">
            <span className="workflow-card-icon" aria-hidden="true">
              ▧
            </span>
            <span className="workflow-card-copy">
              <strong>需求中心</strong>
              <small>维护需求文档与不可覆盖的历史版本。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              ›
            </span>
          </Link>
        </div>
      </section>

      <section className="dashboard-section" aria-labelledby="coming-title">
        <div className="dashboard-section-heading">
          <div>
            <h2 id="coming-title">后续建设模块</h2>
            <p>这些模块会在业务接口和完整交互验收后逐步开放。</p>
          </div>
        </div>
        <div className="workflow-grid">
          <Link className="workflow-card" to="/test-points">
            <span className="workflow-card-icon" aria-hidden="true">
              ◎
            </span>
            <span className="workflow-card-copy">
              <strong>测试点中心</strong>
              <small>检查需求澄清准入，生成并维护可追溯的测试点。</small>
            </span>
            <span className="workflow-card-arrow" aria-hidden="true">
              ›
            </span>
          </Link>
          <div className="dashboard-note">
            测试用例中心与 AI
            任务中心仍在建设中；当前不展示虚构统计数据，也不会开放尚未实现的操作入口。
          </div>
        </div>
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
