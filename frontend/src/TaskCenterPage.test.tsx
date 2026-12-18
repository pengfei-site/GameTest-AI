import { cleanup, render, screen } from "@testing-library/react";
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
  getCurrentUser: vi
    .fn()
    .mockResolvedValue({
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

describe("AI task center route", () => {
  it("renders the task center and active navigation entry", async () => {
    /** 验证 AI 任务中心路由已接入应用壳并显示真实工作区标题。 */
    window.history.pushState({}, "", "/tasks");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "AI 任务中心" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /AI 任务中心/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText("尚未选择组织")).toBeInTheDocument();
  });
});
