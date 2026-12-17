import { apiRequest } from "./api";
import type { ApiEnvelope } from "./projectApi";

export type RequirementDocument = {
  id: string;
  title: string;
  description: string | null;
  status: "active" | "archived";
  created_at: string;
};

export type RequirementDocumentVersion = {
  id: string;
  version_no: number;
  original_filename: string | null;
  content_type: string | null;
  extracted_text: string;
  content_sha256: string;
  parse_status: "pending" | "queued" | "running" | "succeeded" | "failed";
  created_at: string;
};

export type RequirementDocumentInput = {
  title: string;
  description?: string | null;
};

export type RequirementVersionInput = {
  extracted_text: string;
  original_filename?: string | null;
  content_type?: string | null;
  parser_name?: string | null;
  parser_version?: string | null;
  parse_metadata?: Record<string, unknown>;
};

export function listRequirementDocuments(projectId: string) {
  return apiRequest<ApiEnvelope<RequirementDocument[]>>(
    `/projects/${projectId}/requirement-documents`,
  );
}

export function createRequirementDocument(
  projectId: string,
  input: RequirementDocumentInput,
) {
  return apiRequest<ApiEnvelope<RequirementDocument>>(
    `/projects/${projectId}/requirement-documents`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export function listRequirementVersions(projectId: string, documentId: string) {
  return apiRequest<ApiEnvelope<RequirementDocumentVersion[]>>(
    `/projects/${projectId}/requirement-documents/${documentId}/versions`,
  );
}

export function createRequirementVersion(
  projectId: string,
  documentId: string,
  input: RequirementVersionInput,
) {
  return apiRequest<ApiEnvelope<RequirementDocumentVersion>>(
    `/projects/${projectId}/requirement-documents/${documentId}/versions`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export function uploadRequirementVersion(
  projectId: string,
  documentId: string,
  file: File,
) {
  const body = new FormData();
  body.append("file", file);
  return apiRequest<ApiEnvelope<RequirementDocumentVersion>>(
    `/projects/${projectId}/requirement-documents/${documentId}/versions`,
    { method: "POST", body },
  );
}

export type AIProviderConfig = {
  id: string;
  status: "active" | "disabled";
  credential_configured: boolean;
};

export type AIModelConfig = {
  id: string;
  provider_config_id: string;
  model_code: string;
  display_name: string;
  is_enabled: boolean;
};

export type PromptTemplate = {
  id: string;
  code: string;
  name: string;
  business_type: string;
  is_enabled: boolean;
};

export type PromptVersion = {
  id: string;
  prompt_template_id: string;
  version_no: number;
  requirement_analysis_1_0_compatible: boolean;
};

export type RequirementAnalysis = {
  id: string;
  document_version_id: string;
  revision_no: number;
  is_current: boolean;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  analysis_schema_version: string;
  analysis_result: Record<string, unknown> | null;
  analysis_sha256: string | null;
  source_content_sha256: string;
  created_at: string;
  finished_at: string | null;
};

export type RequirementResolutionEvent = {
  id: string;
  question_id: string;
  analysis_id: string;
  revision_no: number;
  action: "resolved" | "revised" | "reopened";
  resolution_text: string | null;
  comment: string | null;
  actor_user_id: string;
  created_at: string;
};

export type RequirementQuestion = {
  id: string;
  analysis_id: string;
  question_no: number;
  question_id: string;
  question_key: string;
  question_text: string;
  source_text: string | null;
  question_type:
    | "ambiguity"
    | "missing_information"
    | "conflict"
    | "unverifiable"
    | "dependency"
    | null;
  related_rule_ids: string[];
  impact: "high" | "medium" | "low" | "unknown" | null;
  suggested_resolution: string | null;
  current_status: "pending" | "confirmed";
  clarification_revision: number;
  latest_event: RequirementResolutionEvent | null;
};

export type RequirementResolutionEventInput = {
  action: "resolved" | "revised" | "reopened";
  resolution_text?: string | null;
  comment?: string | null;
  expected_clarification_revision: number;
};

export function listRequirementQuestions(
  projectId: string,
  analysisId: string,
) {
  return apiRequest<ApiEnvelope<RequirementQuestion[]>>(
    `/projects/${projectId}/analyses/${analysisId}/questions`,
  );
}

export function listRequirementQuestionEvents(
  projectId: string,
  analysisId: string,
  questionId: string,
) {
  return apiRequest<ApiEnvelope<RequirementResolutionEvent[]>>(
    `/projects/${projectId}/analyses/${analysisId}/questions/${questionId}/events`,
  );
}

export function appendRequirementResolutionEvent(
  projectId: string,
  analysisId: string,
  questionId: string,
  input: RequirementResolutionEventInput,
) {
  return apiRequest<ApiEnvelope<RequirementResolutionEvent>>(
    `/projects/${projectId}/analyses/${analysisId}/questions/${questionId}/resolution-events`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export type RequirementAnalysisTask = {
  analysis: RequirementAnalysis;
  task: {
    id: string;
    task_type: string;
    status: string;
    business_type: string;
    business_id: string;
    created_at: string;
  };
};

export function listAIProviders(organizationId: string) {
  return apiRequest<ApiEnvelope<AIProviderConfig[]>>(
    `/organizations/${organizationId}/ai/providers`,
  );
}

export function listAIModels(organizationId: string) {
  return apiRequest<ApiEnvelope<AIModelConfig[]>>(
    `/organizations/${organizationId}/ai/models`,
  );
}

export function listPromptTemplates(organizationId: string) {
  return apiRequest<ApiEnvelope<PromptTemplate[]>>(
    `/organizations/${organizationId}/prompts`,
  );
}

export function listPromptVersions(
  organizationId: string,
  promptTemplateId: string,
) {
  return apiRequest<ApiEnvelope<PromptVersion[]>>(
    `/organizations/${organizationId}/prompts/${promptTemplateId}/versions`,
  );
}

export function listRequirementAnalyses(projectId: string, documentId: string) {
  return apiRequest<ApiEnvelope<RequirementAnalysis[]>>(
    `/projects/${projectId}/requirement-documents/${documentId}/analyses`,
  );
}

export function createRequirementAnalysisTask(
  projectId: string,
  documentId: string,
  versionId: string,
  input: {
    model_config_id: string;
    prompt_version_id: string;
    analysis_contract_version: "requirement-analysis-1.0";
    analysis_schema_version?: string;
  },
  idempotencyKey: string,
) {
  return apiRequest<ApiEnvelope<RequirementAnalysisTask>>(
    `/projects/${projectId}/requirement-documents/${documentId}/versions/${versionId}/analysis-tasks`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    },
  );
}
