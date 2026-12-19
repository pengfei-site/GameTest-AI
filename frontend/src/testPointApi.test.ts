import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./api";
import { getTestPointSourceContext, listBatchTestPoints, updateTestPoint } from "./testPointApi";

vi.mock("./api", () => ({ apiRequest: vi.fn() }));

const mockedApiRequest = vi.mocked(apiRequest);

beforeEach(() => {
  vi.clearAllMocks();
});

describe("TestPoint API client", () => {
  it("loads the immutable source context by batch", async () => {
    mockedApiRequest.mockResolvedValue({ data: {}, meta: {} } as never);

    await getTestPointSourceContext("project-1", "batch-1");

    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/projects/project-1/test-point-generation-batches/batch-1/source-context",
    );
  });

  it("loads TestPoints with server-owned module metadata", async () => {
    const point = {
      id: "point-1",
      analysis_id: "analysis-1",
      module_id: "module-1",
      module_key: "REFUND",
      module_name: "订单退款模块",
      is_other: false,
      generation_batch_id: "batch-1",
      point_key: "TP-0001",
      current_version_no: 1,
      content: {
        module: "订单退款模块",
        point_id: "TP-0001",
        requirement_id: "R-001",
        category: "positive",
        title: "有效退款",
        test_objective: "验证退款",
        coverage_description: "覆盖退款成功",
        priority: "P1",
        source_rule: "允许退款",
      },
      status: "active",
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    };
    mockedApiRequest.mockResolvedValue({ data: [point], meta: {} } as never);

    const response = await listBatchTestPoints("project-1", "batch-1");

    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/projects/project-1/test-point-generation-batches/batch-1/test-points",
    );
    expect(response.data[0]).toMatchObject({
      analysis_id: "analysis-1",
      module_id: "module-1",
      module_key: "REFUND",
      module_name: "订单退款模块",
      is_other: false,
    });
  });

  it("submits versioned edits with the expected version and change summary", async () => {
    mockedApiRequest.mockResolvedValue({ data: {}, meta: {} } as never);
    const content = {
      module: "登录模块",
      point_id: "TP-001",
      requirement_id: "BR-001",
      category: "positive" as const,
      title: "有效账号登录",
      test_objective: "验证有效账号能够登录",
      coverage_description: "输入正确账号和密码",
      priority: "P1" as const,
      source_rule: "账号密码正确时允许登录",
    };

    await updateTestPoint("project-1", "point-1", {
      expected_version_no: 3,
      content,
      change_summary: "补充正向路径",
    });

    expect(mockedApiRequest).toHaveBeenCalledWith(
      "/projects/project-1/test-points/point-1",
      {
        method: "PATCH",
        body: JSON.stringify({
          expected_version_no: 3,
          content,
          change_summary: "补充正向路径",
        }),
      },
    );
  });
});
