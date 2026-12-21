import { apiRequest } from "./api";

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

export type OrganizationPermissions = {
  organization_id: string;
  role_code: string;
  permission_codes: string[];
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

export async function getOrganizationPermissions(organizationId: string) {
  return apiRequest<ApiEnvelope<OrganizationPermissions>>(
    `/organizations/${organizationId}/me/permissions`,
  );
}

export async function logout() {
  return apiRequest<void>("/auth/logout", { method: "POST" });
}
