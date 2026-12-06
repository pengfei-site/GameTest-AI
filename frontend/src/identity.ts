import { apiRequest, restoreSession } from "./api";

export type ApiEnvelope<T> = { data: T; meta: { request_id: string } };
export type AccessToken = {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
};
export type CurrentUser = {
  id: string;
  email: string;
  display_name: string;
};
export type Organization = {
  id: string;
  name: string;
  slug: string;
  status: "active" | "suspended";
  created_at: string;
};

export async function login(email: string, password: string) {
  return apiRequest<ApiEnvelope<AccessToken>>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function getCurrentUser() {
  return apiRequest<ApiEnvelope<CurrentUser>>("/me");
}

export async function listMyOrganizations() {
  return apiRequest<ApiEnvelope<Organization[]>>("/me/organizations");
}

export async function logout() {
  if (!(await restoreSession())) return;
  return apiRequest<void>("/auth/logout", { method: "POST" });
}
