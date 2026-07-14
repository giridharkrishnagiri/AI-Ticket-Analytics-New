import { apiBaseUrl, requestJson } from "./client";

export type CmdbLoadResponse = {
  project_id: string;
  source_filename: string;
  sheet_name: string | null;
  ci_rows_loaded: number;
  ci_rows_skipped_blank: number;
  groups_loaded: number;
  groups_in_scope: number;
  groups_out_of_scope: number;
  tickets_enriched: number;
  tickets_in_scope: number;
  tickets_out_of_scope: number;
  total_tickets: number;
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

export async function uploadCmdb(formData: FormData): Promise<CmdbLoadResponse> {
  const response = await fetch(`${apiBaseUrl}/inventory/upload`, {
    method: "POST",
    body: formData,
  });
  if (!response.ok) {
    let detail = `CMDB upload failed with HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<CmdbLoadResponse>;
}

export function getInventorySummary(projectId: string): Promise<InventorySummary> {
  const params = new URLSearchParams({ project_id: projectId });
  return requestJson<InventorySummary>(`/inventory/summary?${params.toString()}`);
}
