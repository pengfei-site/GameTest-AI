import { useAuthStore } from "./authStore";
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
let refreshInFlight: Promise<boolean> | null = null;

async function refreshRequest(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const response = await fetch(`${base}/auth/refresh`, {
          method: "POST",
          headers: { Accept: "application/json" },
          credentials: "include",
        });
        if (!response.ok) {
          useAuthStore.getState().clear();
          return false;
        }
        const payload = (await response.json()) as {
          data?: { access_token?: string };
        };
        if (!payload.data?.access_token) {
          useAuthStore.getState().clear();
          return false;
        }
        useAuthStore.getState().setAccessToken(payload.data.access_token);
        return true;
      } catch {
        useAuthStore.getState().clear();
        return false;
      }
    })().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

export async function restoreSession(): Promise<boolean> {
  return refreshRequest();
}

async function parseError(response: Response): Promise<ApiError> {
  let body: ApiErrorBody | undefined;
  try {
    body = (await response.json()) as ApiErrorBody;
  } catch {
    /* Keep HTTP status for non-JSON errors. */
  }
  return new ApiError(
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

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const request = async () => {
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");

    const token = getAccessToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    if (
      init.body &&
      !(typeof FormData !== "undefined" && init.body instanceof FormData) &&
      !headers.has("Content-Type")
    ) {
      headers.set("Content-Type", "application/json");
    }

    return fetch(`${base}/${path.replace(/^\//, "")}`, {
      ...init,
      headers,
      credentials: init.credentials ?? "include",
    });
  };

  let response = await request();
  const isAuthEndpoint = /^auth\/(login|refresh|logout)$/.test(
    path.replace(/^\//, ""),
  );
  if (response.status === 401 && !isAuthEndpoint && (await refreshRequest())) {
    response = await request();
  }

  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** 请求原始文件响应并复用普通 API 的 Bearer Token、Cookie 与 401 刷新逻辑。 */
export async function apiFileRequest(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const request = async () => {
    const headers = new Headers(init.headers);
    headers.set(
      "Accept",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    );
    const token = getAccessToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    return fetch(`${base}/${path.replace(/^\//, "")}`, {
      ...init,
      headers,
      credentials: init.credentials ?? "include",
    });
  };
  let response = await request();
  const normalizedPath = path.replace(/^\//, "");
  const isAuthEndpoint = /^auth\/(login|refresh|logout)$/.test(normalizedPath);
  if (
    response.status === 401 &&
    !isAuthEndpoint &&
    (await refreshRequest())
  ) {
    response = await request();
  }
  if (!response.ok) throw await parseError(response);
  return response;
}

/** 请求 SSE 流并复用普通 API 的 Bearer Token、Cookie 与 401 刷新逻辑。 */
export async function apiStreamRequest(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const request = async () => {
    const headers = new Headers(init.headers);
    headers.set("Accept", "text/event-stream");

    const token = getAccessToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", "Bearer " + token);
    }

    return fetch(base + "/" + path.replace(/^\/+/, ""), {
      ...init,
      headers,
      credentials: init.credentials ?? "include",
    });
  };

  let response = await request();
  const normalizedPath = path.replace(/^\/+/, "");
  const isAuthEndpoint = /^auth\/(login|refresh|logout)$/.test(normalizedPath);
  if (response.status === 401 && !isAuthEndpoint && (await refreshRequest())) {
    response = await request();
  }
  if (!response.ok) throw await parseError(response);
  return response;
}
