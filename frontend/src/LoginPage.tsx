import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError } from "./api";
import { useAuthStore } from "./authStore";
import { setAccessToken as setApiAccessToken } from "./authToken";
import { getCurrentUser, listMyOrganizations, login } from "./identity";

export function LoginPage() {
  const navigate = useNavigate();
  const token = useAuthStore((state) => state.accessToken);
  const setIdentity = useAuthStore((state) => state.setIdentity);
  const clear = useAuthStore((state) => state.clear);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (token) return <Navigate to="/" replace />;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const result = await login(email.trim(), password);
      setApiAccessToken(result.data.access_token);
      const [user, organizations] = await Promise.all([
        getCurrentUser(),
        listMyOrganizations(),
      ]);
      useAuthStore.getState().setAccessToken(result.data.access_token);
      setIdentity(user.data, organizations.data);
      navigate("/", { replace: true });
    } catch (cause) {
      clear();
      setError(
        cause instanceof ApiError
          ? cause.message
          : "登录暂时无法完成，请检查网络后重试。",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <form className="login-card" onSubmit={handleSubmit}>
        <div className="logo">GT</div>
        <small>GAMETEST AI WORKSPACE</small>
        <h1>登录工作台</h1>
        <p>使用已由管理员创建并启用的账号登录。</p>
        <label htmlFor="login-email">邮箱</label>
        <input
          id="login-email"
          type="email"
          autoComplete="username"
          required
          maxLength={320}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="login-password">密码</label>
        <input
          id="login-password"
          type="password"
          autoComplete="current-password"
          required
          minLength={1}
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        {error && (
          <p className="login-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={submitting}>
          {submitting ? "正在登录…" : "登录"}
        </button>
      </form>
    </main>
  );
}
