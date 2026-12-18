import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./api";
import { getTestPointSourceContext, updateTestPoint } from "./testPointApi";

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
