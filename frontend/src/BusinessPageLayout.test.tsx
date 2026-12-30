import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  BusinessPageHeader,
  BusinessPageToolbar,
} from "./BusinessPageLayout";

describe("shared business page layout", () => {
  it("renders a consistent page heading with optional primary actions", () => {
    render(
      <BusinessPageHeader
        eyebrow="WORKSPACE / REQUIREMENTS"
        title="需求管理"
        description="管理需求文档和版本。"
        actions={<button type="button">新建需求文档</button>}
      />,
    );

    expect(
      screen.getByRole("banner", { name: "WORKSPACE / REQUIREMENTS" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "需求管理" }),
    ).toBeInTheDocument();
    expect(screen.getByText("管理需求文档和版本。")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "新建需求文档" }),
    ).toBeInTheDocument();
  });

  it("renders filter controls as a named, accessible toolbar group", () => {
    render(
      <BusinessPageToolbar label="任务筛选" className="task-toolbar">
        <label>
          任务状态
          <select aria-label="任务状态筛选">
            <option>全部状态</option>
          </select>
        </label>
      </BusinessPageToolbar>,
    );

    const toolbar = screen.getByRole("group", { name: "任务筛选" });
    expect(toolbar).toHaveClass("business-page-toolbar", "task-toolbar");
    expect(
      within(toolbar).getByRole("combobox", { name: "任务状态筛选" }),
    ).toBeInTheDocument();
  });

  it("omits the actions region when a page has no primary action", () => {
    const { container } = render(
      <BusinessPageHeader
        eyebrow="TEST ASSETS"
        title="测试点中心"
        description="查看测试点。"
      />,
    );

    expect(container.querySelector(".business-page-actions")).toBeNull();
  });
});
