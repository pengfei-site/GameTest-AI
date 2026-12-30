import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  BusinessPageHeader,
  BusinessPageToolbar,
  BusinessSplitLayout,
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
      screen.getByRole("banner", { name: "需求管理" }),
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

describe("shared business split layout", () => {
  it("provides a named layout group without taking ownership of its panes", () => {
    render(
      <BusinessSplitLayout
        className="test-point-workspace"
        label="测试点列表与详情"
      >
        <aside aria-label="测试点列表">列表内容</aside>
        <section aria-label="测试点详情">详情内容</section>
      </BusinessSplitLayout>,
    );

    const layout = screen.getByRole("group", { name: "测试点列表与详情" });
    expect(layout).toHaveClass("business-split-layout", "test-point-workspace");
    expect(
      within(layout).getByRole("complementary", { name: "测试点列表" }),
    ).toHaveTextContent("列表内容");
    expect(
      within(layout).getByRole("region", { name: "测试点详情" }),
    ).toHaveTextContent("详情内容");
  });
});
