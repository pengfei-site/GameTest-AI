import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { LoginPage } from "./LoginPage";
import { useAuthStore } from "./authStore";
import { getCurrentUser, listMyOrganizations, login } from "./identity";

vi.mock("./identity", () => ({
  login: vi.fn(),
  getCurrentUser: vi.fn(),
  listMyOrganizations: vi.fn(),
  logout: vi.fn(),
}));

const mockedLogin = vi.mocked(login);
const mockedGetCurrentUser = vi.mocked(getCurrentUser);
const mockedListOrganizations = vi.mocked(listMyOrganizations);

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<h1>工作台已进入</h1>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  useAuthStore.getState().clear();
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
  useAuthStore.getState().clear();
});

describe("Identity login", () => {
  it("logs in, loads current identity and organizations, then enters workspace", async () => {
    mockedLogin.mockResolvedValue({
      data: {
        access_token: "memory-token",
        token_type: "bearer",
        expires_at: "2026-12-06T10:00:00Z",
      },
      meta: { request_id: "request-1" },
    });
    mockedGetCurrentUser.mockResolvedValue({
      data: {
        id: "user-1",
        email: "user@example.com",
        display_name: "User",
      },
      meta: { request_id: "request-2" },
    });
    mockedListOrganizations.mockResolvedValue({
      data: [
        {
          id: "org-1",
          name: "Example Org",
          slug: "example",
          status: "active",
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
      meta: { request_id: "request-3" },
    });

    renderLogin();
    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "user@example.com" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "correct-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(
      await screen.findByRole("heading", { name: "工作台已进入" }),
    ).toBeInTheDocument();
    expect(mockedLogin).toHaveBeenCalledWith(
      "user@example.com",
      "correct-password",
    );
    expect(mockedGetCurrentUser).toHaveBeenCalledOnce();
    expect(mockedListOrganizations).toHaveBeenCalledOnce();
    expect(useAuthStore.getState().activeOrganizationId).toBe("org-1");
  });

  it("shows a stable API error and does not retain a failed session", async () => {
    mockedLogin.mockRejectedValue(
      new ApiError("邮箱或密码错误", 401, "UNAUTHENTICATED"),
    );
    renderLogin();
    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "user@example.com" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "wrong-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "邮箱或密码错误",
    );
    expect(useAuthStore.getState().accessToken).toBeNull();
  });

  it("clears the temporary token if identity bootstrap fails after login", async () => {
    mockedLogin.mockResolvedValue({
      data: {
        access_token: "temporary-token",
        token_type: "bearer",
        expires_at: "2026-12-06T10:00:00Z",
      },
      meta: { request_id: "request-1" },
    });
    mockedGetCurrentUser.mockRejectedValue(
      new ApiError("登录状态已失效", 401, "UNAUTHENTICATED"),
    );
    renderLogin();
    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "user@example.com" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "correct-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(useAuthStore.getState().accessToken).toBeNull(),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "登录状态已失效",
    );
  });
});
