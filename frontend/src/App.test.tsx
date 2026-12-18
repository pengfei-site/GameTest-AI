import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { useAuthStore } from "./authStore";
import { setAccessToken } from "./authToken";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  restoreSession: vi.fn(async () => {
    setAccessToken("test-access-token");
    return true;
  }),
}));

vi.mock("./identity", () => ({
  getCurrentUser: vi.fn().mockResolvedValue({
    data: {
      id: "user-1",
      email: "tester@example.com",
      display_name: "Tester",
    },
  }),
  listMyOrganizations: vi.fn().mockResolvedValue({ data: [] }),
  logout: vi.fn(),
}));

beforeEach(() => {
  setAccessToken("test-access-token");
  useAuthStore.getState().setAccessToken("test-access-token");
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
  it("renders workspace and navigation", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: /让测试工作更清晰/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "工作区导航" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /工作台/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText("tester@example.com")).toBeInTheDocument();
  });

  it("shows real workflow entry points without fabricated dashboard metrics", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "核心工作流程" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /项目中心.*创建和管理项目/ }),
    ).toHaveAttribute("href", "/projects");
    expect(
      screen.getByRole("link", { name: /需求中心.*维护需求文档/ }),
    ).toHaveAttribute("href", "/requirements");
    expect(screen.getByText(/不展示虚构统计数据/)).toBeInTheDocument();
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
    expect(screen.getByText("尚未选择组织")).toBeInTheDocument();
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
