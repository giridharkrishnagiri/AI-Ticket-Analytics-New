import { apiBaseUrl, requestJson } from "./client";

export type CiLoadResponse = {
  project_id: string;
  source_filename: string;
  sheet_name: string | null;
  ci_rows_loaded: number;
  ci_rows_skipped_blank: number;
};

export type ScopeLoadResponse = {
  project_id: string;
  source_filename: string;
  groups_loaded: number;
  groups_in_scope: number;
  groups_out_of_scope: number;
  groups_skipped_blank: number;
};

export type EnrichResponse = {
  project_id: string;
  tickets_enriched: number;
  tickets_in_scope: number;
  tickets_out_of_scope: number;
  total_tickets: number;
};

export type ApplyScopeResponse = {
  project_id: string;
  in_scope: number;
  out_of_scope: number;
};

export type InventorySummary = {
  project_id: string;
  total_ci: number;
  total_groups: number;
  in_scope_groups: number;
  out_of_scope_groups: number;
  tickets_enriched: number;
  tickets_in_scope: number;
  tickets_out_of_scope: number;
  total_tickets: number;
};

async function postFormData<T>(url: string, formData: FormData): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${url}`, { method: "POST", body: formData });
  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch { /* ignore */ }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function uploadCmdb(formData: FormData): Promise<CiLoadResponse> {
  return postFormData<CiLoadResponse>("/inventory/upload", formData);
}

export function uploadScopeFile(formData: FormData): Promise<ScopeLoadResponse> {
  return postFormData<ScopeLoadResponse>("/inventory/upload-scope", formData);
}

export function enrichTickets(projectId: string): Promise<EnrichResponse> {
  const params = new URLSearchParams({ project_id: projectId });
  return requestJson<EnrichResponse>(`/inventory/enrich?${params.toString()}`, { method: "POST" });
}

export function getInventorySummary(projectId: string): Promise<InventorySummary> {
  const params = new URLSearchParams({ project_id: projectId });
  return requestJson<InventorySummary>(`/inventory/summary?${params.toString()}`);
}

export function applyScope(projectId: string): Promise<ApplyScopeResponse> {
  return requestJson<ApplyScopeResponse>("/normalization/apply-scope", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId }),
  });
}

export const scopeTemplateUrl = `${apiBaseUrl}/inventory/scope-template`;
