export type ApiErrorBody = { code?: string; message?: string; detail?: string };
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code?: string,
    public readonly body?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
const base = (import.meta.env.VITE_API_BASE_URL ?? "/api/v2").replace(
  /\/$/,
  "",
);
export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !headers.has("Content-Type"))
    headers.set("Content-Type", "application/json");
  const response = await fetch(`${base}/${path.replace(/^\//, "")}`, {
    ...init,
    headers,
    credentials: init.credentials ?? "include",
  });
  if (!response.ok) {
    let body: ApiErrorBody | undefined;
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      /* Preserve the HTTP status when the response is not JSON. */
    }
    throw new ApiError(
      body?.message ?? body?.detail ?? response.statusText ?? "请求失败",
      response.status,
      body?.code,
      body,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
