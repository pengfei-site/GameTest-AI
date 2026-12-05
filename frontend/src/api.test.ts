import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest } from "./api";
afterEach(() => vi.unstubAllGlobals());
describe("API client", () => {
  it("uses the frozen OpenAPI server prefix", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await apiRequest("/health");
    expect(fetchMock.mock.calls[0]?.[0]).toContain("/api/v1/health");
  });
  it("parses structured API errors and preserves status", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(
            JSON.stringify({
              code: "PROJECT_NOT_FOUND",
              message: "项目不存在",
            }),
            { status: 404, headers: { "Content-Type": "application/json" } },
          ),
        ),
    );
    await expect(apiRequest("/projects/missing")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      code: "PROJECT_NOT_FOUND",
      message: "项目不存在",
    } satisfies Partial<ApiError>);
  });
  it("uses cookie credentials without embedding authorization secrets", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await apiRequest("/health");
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
      credentials: "include",
    });
    expect(
      new Headers(fetchMock.mock.calls[0]?.[1]?.headers).has("Authorization"),
    ).toBe(false);
  });
});
