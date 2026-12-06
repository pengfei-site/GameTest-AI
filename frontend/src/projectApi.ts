import { apiRequest } from "./api";

export type ApiEnvelope<T> = {
  data: T;
  meta: {
    request_id: string;
    page?: number;
    page_size?: number;
    total?: number;
  };
};

export type Project = {
  id: string;
  organization_id: string;
  name: string;
  key: string;
  description: string | null;
  status: "active" | "archived";
  created_by: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  deleted_previous_status: "active" | "archived" | null;
};

export type ProjectInput = {
  name: string;
  key: string;
  description?: string | null;
};

export type ProjectUpdate = {
  name?: string;
  description?: string | null;
  status?: "active" | "archived";
};

export async function listProjects(
  organizationId: string,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return apiRequest<ApiEnvelope<Project[]>>(
    `/organizations/${organizationId}/projects?${query}`,
  );
}

export async function listDeletedProjects(organizationId: string) {
  return apiRequest<ApiEnvelope<Project[]>>(
    `/organizations/${organizationId}/projects/deleted`,
  );
}

export async function restoreProject(projectId: string) {
  return apiRequest<ApiEnvelope<Project>>(`/projects/${projectId}/restore`, {
    method: "POST",
  });
}

export async function createProject(
  organizationId: string,
  input: ProjectInput,
) {
  return apiRequest<ApiEnvelope<Project>>(
    `/organizations/${organizationId}/projects`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export async function getProject(projectId: string) {
  return apiRequest<ApiEnvelope<Project>>(`/projects/${projectId}`);
}

export async function updateProject(projectId: string, input: ProjectUpdate) {
  return apiRequest<ApiEnvelope<Project>>(`/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteProject(projectId: string) {
  return apiRequest<void>(`/projects/${projectId}`, { method: "DELETE" });
}
