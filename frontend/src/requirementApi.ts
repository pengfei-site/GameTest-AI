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
    `/projects/${projectId}/requirement-documents/${documentId}/versions/upload`,
    { method: "POST", body },
  );
}
