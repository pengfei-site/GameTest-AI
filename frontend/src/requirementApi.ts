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
};

export type RequirementAnalysisModule = {
  module_id: string;
  module_key: string;
  module_name: string;
  is_other: boolean;
};

export type RequirementBusinessRule = {
  rule_id: string;
  module_id?: string;
  module_key?: string;
  rule_text: string;
  source_text: string;
  status: "confirmed" | "needs_confirmation";
};

export type RequirementAnalysisResult = Record<string, unknown> & {
  summary?: string;
  modules?: RequirementAnalysisModule[];
  business_rules?: RequirementBusinessRule[];
};

export type RequirementAnalysis = {
  id: string;
  requirement_document_id?: string;
  document_version_id: string;
  revision_no: number;
  is_current: boolean;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  analysis_schema_version: string;
  analysis_result: RequirementAnalysisResult | null;
  modules?: RequirementAnalysisModule[];
  analysis_sha256: string | null;
  source_content_sha256: string;
  clarification_revision: number;
  created_at: string;
  finished_at: string | null;
};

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

export function getRequirementAnalysis(projectId: string, analysisId: string) {
  return apiRequest<ApiEnvelope<RequirementAnalysis>>(
    `/projects/${projectId}/analyses/${analysisId}`,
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

export type RequirementResolutionAction = "resolved" | "revised" | "reopened";

export type RequirementResolutionEvent = {
  id: string;
  question_id: string;
  analysis_id: string;
  module_id: string;
  module_name: string;
  action: RequirementResolutionAction;
  resolution_text: string | null;
  comment: string | null;
  revision_no: number;
  actor_user_id: string;
  created_at: string;
};

export type RequirementQuestion = {
  id: string;
  analysis_id: string;
  module_id: string;
  module_name: string;
  question_no: number;
  question_key: string | null;
  question_text: string;
  source_text: string | null;
  current_status: "pending" | "confirmed";
  latest_event: RequirementResolutionEvent | null;
};

export type RequirementReadinessBlocker = {
  code: "ANALYSIS_NOT_READY" | "UNRESOLVED_QUESTIONS";
  message: string;
  question_ids?: string[];
};

export type RequirementGenerationReadiness = {
  analysis_id: string;
  can_generate_test_points: boolean;
  blockers: RequirementReadinessBlocker[];
  clarification_revision: number;
};

export type RequirementResolutionEventInput = {
  action: RequirementResolutionAction;
  resolution_text?: string | null;
  comment?: string | null;
  expected_clarification_revision: number;
};

export type TestPointGenerationTask = {
  task_id: string;
  resource_type: "test_point_generation_batch";
  resource_id: string;
  status: "queued";
  status_url: string;
  events_url: string;
};

export function listRequirementQuestions(
  projectId: string,
  analysisId: string,
) {
  return apiRequest<ApiEnvelope<RequirementQuestion[]>>(
    `/projects/${projectId}/analyses/${analysisId}/questions`,
  );
}

export function listRequirementResolutionEvents(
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

export function getRequirementGenerationReadiness(
  projectId: string,
  analysisId: string,
) {
  return apiRequest<ApiEnvelope<RequirementGenerationReadiness>>(
    `/projects/${projectId}/analyses/${analysisId}/generation-readiness`,
  );
}

export function createTestPointGenerationBatch(
  projectId: string,
  analysisId: string,
  input: {
    expected_clarification_revision: number;
    generation_profile?: string;
    options?: Record<string, unknown>;
  },
  idempotencyKey: string,
) {
  return apiRequest<ApiEnvelope<TestPointGenerationTask>>(
    `/projects/${projectId}/analyses/${analysisId}/test-point-generation-batches`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    },
  );
}
