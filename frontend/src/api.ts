import { getAccessToken } from "./authToken";

export type ApiErrorBody = {
  code?: string;
  message?: string;
  detail?: string;
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
};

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

const base = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(
  /\/$/,
  "",
);

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");

  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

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
      /* Keep HTTP status for non-JSON errors. */
    }

    throw new ApiError(
      body?.error?.message ??
        body?.message ??
        body?.detail ??
        response.statusText ??
        "请求失败",
      response.status,
      body?.error?.code ?? body?.code,
      body,
    );
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
