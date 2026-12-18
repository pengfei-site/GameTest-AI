import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, apiStreamRequest, restoreSession } from "./api";
import { getAccessToken, setAccessToken } from "./authToken";
import { useAuthStore } from "./authStore";

afterEach(() => {
  vi.unstubAllGlobals();
  useAuthStore.getState().clear();
  setAccessToken(null);
});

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
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            code: "PROJECT_NOT_FOUND",
            message: "项目不存在",
          }),
          {
            status: 404,
            headers: { "Content-Type": "application/json" },
          },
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

  it("preserves the browser-generated multipart content type boundary", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);
    const body = new FormData();
    body.append(
      "file",
      new File(["requirements"], "requirements.txt", { type: "text/plain" }),
    );
    await apiRequest(
      "/projects/project-1/requirement-documents/document-1/versions",
      {
        method: "POST",
        body,
      },
    );
    const request = fetchMock.mock.calls[0]?.[1];
    expect(request?.body).toBe(body);
    expect(new Headers(request?.headers).has("Content-Type")).toBe(false);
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

  it("injects the in-memory bearer token without persisting it", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("short-lived-test-token");
    await apiRequest("/me");
    expect(
      new Headers(fetchMock.mock.calls[0]?.[1]?.headers).get("Authorization"),
    ).toBe("Bearer short-lived-test-token");
    expect(window.localStorage.getItem("access_token")).toBeNull();
  });

  it("parses the documented nested error envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "UNAUTHENTICATED",
              message: "登录状态已失效",
              retryable: false,
            },
            meta: {
              request_id: "00000000-0000-4000-8000-000000000001",
            },
          }),
          {
            status: 401,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );
    await expect(apiRequest("/me")).rejects.toMatchObject({
      status: 401,
      code: "UNAUTHENTICATED",
      message: "登录状态已失效",
    });
  });

  it("restores a session from the HttpOnly refresh cookie", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ data: { access_token: "restored-access-token" } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ data: { id: "user-1" } }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    expect(await restoreSession()).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/auth/refresh"),
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
    await apiRequest("/me");
    expect(
      new Headers(fetchMock.mock.calls[1]?.[1]?.headers).get("Authorization"),
    ).toBe("Bearer restored-access-token");
  });

  it("refreshes once after an expired access token and retries the API request", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "expired" }), { status: 401 }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ data: { access_token: "rotated-access-token" } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ data: { id: "user-1" } }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("expired-access-token");
    await expect(apiRequest("/me")).resolves.toMatchObject({
      data: { id: "user-1" },
    });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(
      new Headers(fetchMock.mock.calls[2]?.[1]?.headers).get("Authorization"),
    ).toBe("Bearer rotated-access-token");
  });

  it("does not restore a session when the refresh cookie is rejected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("{}", { status: 401 })),
    );
    setAccessToken("stale-token");
    expect(await restoreSession()).toBe(false);
    expect(getAccessToken()).toBeNull();
  });

  it("sends bearer authentication on SSE requests without exposing tokens in the URL", async () => {
    /** 验证 SSE 请求携带内存中的 Bearer Token，且不会把 Token 写入 URL。 */
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(": keep-alive\n\n", {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("sse-access-token");
    await apiStreamRequest("/projects/project-1/tasks/task-1/events/stream");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("Authorization")).toBe(
      "Bearer sse-access-token",
    );
    expect(url).not.toContain("sse-access-token");
    expect(init.credentials).toBe("include");
  });

  it("refreshes an expired bearer token before retrying an SSE request", async () => {
    /** 验证 SSE 收到 401 后复用 HttpOnly Refresh Cookie 更新 Token 并重试。 */
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("expired", { status: 401 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ data: { access_token: "refreshed-sse-token" } }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(": keep-alive\n\n", {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("expired-sse-token");
    const response = await apiStreamRequest(
      "/projects/project-1/tasks/task-1/events/stream",
    );
    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(
      new Headers(fetchMock.mock.calls[2]?.[1]?.headers).get("Authorization"),
    ).toBe("Bearer refreshed-sse-token");
  });
});
