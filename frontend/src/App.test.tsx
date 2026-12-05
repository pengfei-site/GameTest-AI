import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "./App";
afterEach(() => {
  cleanup();
  document.documentElement.removeAttribute("data-theme");
});
describe("application shell", () => {
  it("renders workspace and navigation", () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(
      screen.getByRole("heading", { name: /让测试工作更清晰/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "工作区导航" }),
    ).toBeInTheDocument();
  });
  it("provides route fallback", () => {
    window.history.pushState({}, "", "/not-found");
    render(<App />);
    expect(
      screen.getByRole("heading", { name: "没有找到这个页面" }),
    ).toBeInTheDocument();
  });
  it("applies selected theme mode", () => {
    window.history.pushState({}, "", "/");
    render(<App />);
    fireEvent.change(screen.getByRole("combobox", { name: "界面主题" }), {
      target: { value: "dark" },
    });
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });
});
