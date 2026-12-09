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
} from "react-router-dom";
import { LoginPage } from "./LoginPage";
import { ProjectDetailPage, ProjectsPage } from "./ProjectsPage";
import { RequirementsPage } from "./RequirementsPage";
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
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function Shell() {
  const navigate = useNavigate();
  const mode = useThemeStore((s) => s.mode);
  const setMode = useThemeStore((s) => s.setMode);
  const user = useAuthStore((s) => s.user);
  const organizations = useAuthStore((s) => s.organizations);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  const selectOrganization = useAuthStore((s) => s.selectOrganization);
  const clearAuth = useAuthStore((s) => s.clear);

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
        <div className="logo">GT</div>
        <strong>GameTest AI</strong>
        <small>测试工程工作台</small>
        <nav aria-label="工作区导航">
          <NavLink to="/" end>
            ⌂ 工作台
          </NavLink>
          <NavLink to="/projects">▤ 项目</NavLink>
          <NavLink to="/requirements">◇ 需求</NavLink>
          <span>
            ✓ 测试资产 <small>即将开放</small>
          </span>
        </nav>
        <footer>V2.0 · Preview</footer>
      </aside>
      <div className="main">
        <header>
          <div>
            <small>GAME TESTING PLATFORM</small>
            <strong>工作区</strong>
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
            <button
              type="button"
              className="logout-button"
              onClick={handleLogout}
            >
              退出登录
            </button>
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
          </div>
        </header>
        <main>
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Home() {
  return (
    <section className="welcome">
      <small>YOUR QUALITY WORKSPACE</small>
      <h1>让测试工作更清晰、更可靠。</h1>
      <p>从需求理解到测试资产管理，逐步构建可追溯的 AI 测试工作流。</p>
      <div className="status">
        <i />
        身份认证已接入 · 业务模块正在分阶段开放
      </div>
    </section>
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
