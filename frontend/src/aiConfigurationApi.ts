import { apiRequest } from "./api";

export type ApiEnvelope<T> = { data: T; meta: { request_id: string } };
export type ProviderCatalog = {
  id: string;
  code: string;
  display_name: string;
  adapter_key: string;
  capabilities: Record<string, unknown>;
  is_enabled: boolean;
};
export type AIProvider = {
  id: string;
  provider_catalog_id: string;
  display_name: string;
  base_url: string | null;
  status: string;
  credential_configured: boolean;
  credential_revoked_at: string | null;
  created_at: string;
  updated_at: string;
};
export type AIModel = {
  id: string;
  provider_config_id: string;
  model_code: string;
  display_name: string;
  parameters: Record<string, unknown>;
  capabilities: Record<string, unknown>;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
};
export type PromptTemplate = {
  id: string;
  organization_id: string | null;
  code: string;
  name: string;
  description: string | null;
  business_type: string;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
};
export type PromptCreatePayload = {
  code: string;
  name: string;
  description?: string | null;
  business_type:
    | "requirement_analysis"
    | "test_point_generation"
    | "test_case_generation"
    | "validation";
  template_text: string;
  variables_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  change_summary?: string | null;
};
export type PromptTemplateUpdatePayload = {
  name?: string;
  description?: string | null;
  is_enabled?: boolean;
};
export type PromptVersionCreatePayload = {
  template_text: string;
  variables_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  change_summary?: string | null;
};
export type PromptCreateResult = {
  template: PromptTemplate;
  initial_version: PromptVersionDetail;
};
export type PromptVersionMetadata = {
  id: string;
  prompt_template_id: string;
  version_no: number;
  content_sha256: string;
  change_summary: string | null;
  created_by: string | null;
  created_at: string;
};
export type PromptVersionDetail = {
  id: string;
  prompt_template_id: string;
  version_no: number;
  template_text: string;
  variables_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  change_summary: string | null;
  created_by: string | null;
  created_at: string;
};
export type AIConfigurationCapabilities = {
  organization_id: string;
  can_read: boolean;
  provider: boolean;
  model: boolean;
  prompt: boolean;
};
export type ProviderCreatePayload = {
  provider_catalog_id: string;
  display_name: string;
  base_url?: string | null;
  credentials: { api_key: string };
};
export type ProviderUpdatePayload = {
  display_name?: string;
  base_url?: string | null;
  status?: "active" | "disabled";
  credentials?: { api_key: string };
};
export type ModelCreatePayload = {
  provider_config_id: string;
  model_code: string;
  display_name: string;
  parameters: Record<string, unknown>;
  capabilities: Record<string, unknown>;
};
export type ModelUpdatePayload = {
  display_name?: string;
  parameters?: Record<string, unknown>;
  capabilities?: Record<string, unknown>;
  is_enabled?: boolean;
};

export type AuditEvent = {
  id: string;
  organization_id: string;
  actor_user_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  before_snapshot: Record<string, unknown> | null;
  after_snapshot: Record<string, unknown> | null;
  changed_fields: string[];
  result: string;
  request_id: string | null;
  created_at: string;
};
export type AuditPage = {
  data: AuditEvent[];
  next_cursor: string | null;
  meta: { request_id: string };
};
export type AuditFilters = {
  resource_type?: string;
  action?: string;
  actor_user_id?: string;
  from?: string;
  to?: string;
  cursor?: string;
  limit?: number;
};

const orgPath = (organizationId: string) =>
  "/organizations/" + encodeURIComponent(organizationId);

export async function listProviderCatalog() {
  return apiRequest<ApiEnvelope<ProviderCatalog[]>>("/ai/providers/catalog");
}
export async function listAIProviders(organizationId: string) {
  return apiRequest<ApiEnvelope<AIProvider[]>>(
    orgPath(organizationId) + "/ai/providers",
  );
}
export async function listAIModels(organizationId: string) {
  return apiRequest<ApiEnvelope<AIModel[]>>(
    orgPath(organizationId) + "/ai/models",
  );
}
export async function createAIModel(
  organizationId: string,
  payload: ModelCreatePayload,
) {
  return apiRequest<ApiEnvelope<AIModel>>(
    orgPath(organizationId) + "/ai/models",
    { method: "POST", body: JSON.stringify(payload) },
  );
}
export async function updateAIModel(
  organizationId: string,
  modelId: string,
  payload: ModelUpdatePayload,
) {
  return apiRequest<ApiEnvelope<AIModel>>(
    orgPath(organizationId) + "/ai/models/" + encodeURIComponent(modelId),
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}
export async function createPromptTemplate(
  organizationId: string,
  payload: PromptCreatePayload,
) {
  return apiRequest<ApiEnvelope<PromptCreateResult>>(
    orgPath(organizationId) + "/prompts",
    { method: "POST", body: JSON.stringify(payload) },
  );
}
export async function updatePromptTemplate(
  organizationId: string,
  templateId: string,
  payload: PromptTemplateUpdatePayload,
) {
  return apiRequest<ApiEnvelope<PromptTemplate>>(
    orgPath(organizationId) + "/prompts/" + encodeURIComponent(templateId),
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}
export async function createPromptVersion(
  organizationId: string,
  templateId: string,
  payload: PromptVersionCreatePayload,
) {
  return apiRequest<ApiEnvelope<PromptVersionDetail>>(
    orgPath(organizationId) +
      "/prompts/" +
      encodeURIComponent(templateId) +
      "/versions",
    { method: "POST", body: JSON.stringify(payload) },
  );
}
export async function listPromptTemplates(organizationId: string) {
  return apiRequest<ApiEnvelope<PromptTemplate[]>>(
    orgPath(organizationId) + "/prompts",
  );
}
export async function listPromptVersionMetadata(
  organizationId: string,
  templateId: string,
) {
  return apiRequest<ApiEnvelope<PromptVersionMetadata[]>>(
    orgPath(organizationId) +
      "/prompts/" +
      encodeURIComponent(templateId) +
      "/versions/metadata",
  );
}
export async function getPromptVersion(
  organizationId: string,
  templateId: string,
  versionId: string,
) {
  return apiRequest<ApiEnvelope<PromptVersionDetail>>(
    orgPath(organizationId) +
      "/prompts/" +
      encodeURIComponent(templateId) +
      "/versions/" +
      encodeURIComponent(versionId),
  );
}
export async function listConfigurationAudit(
  organizationId: string,
  filters: AuditFilters = {},
) {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const query = params.toString();
  return apiRequest<AuditPage>(
    orgPath(organizationId) +
      "/ai/configuration-audit" +
      (query ? "?" + query : ""),
  );
}

export async function getAIConfigurationCapabilities(organizationId: string) {
  return apiRequest<ApiEnvelope<AIConfigurationCapabilities>>(
    orgPath(organizationId) + "/ai/configuration-capabilities",
  );
}
export async function createAIProvider(
  organizationId: string,
  payload: ProviderCreatePayload,
) {
  return apiRequest<ApiEnvelope<AIProvider>>(
    orgPath(organizationId) + "/ai/providers",
    { method: "POST", body: JSON.stringify(payload) },
  );
}
export async function updateAIProvider(
  organizationId: string,
  providerId: string,
  payload: ProviderUpdatePayload,
) {
  return apiRequest<ApiEnvelope<AIProvider>>(
    orgPath(organizationId) + "/ai/providers/" + encodeURIComponent(providerId),
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}
export async function revokeAIProviderCredentials(
  organizationId: string,
  providerId: string,
  reason?: string,
) {
  return apiRequest<ApiEnvelope<AIProvider>>(
    orgPath(organizationId) +
      "/ai/providers/" +
      encodeURIComponent(providerId) +
      "/credentials/revoke",
    { method: "POST", body: JSON.stringify({ reason }) },
  );
}
