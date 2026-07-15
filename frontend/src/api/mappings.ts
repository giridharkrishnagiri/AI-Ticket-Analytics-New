import { requestJson } from "./client";

export type TargetColumn = {
  col: string;
  label: string;
  required: boolean;
  order: number;
  section: string;
};

export type MappingRow = {
  target_col: string;
  label: string;
  required: boolean;
  section: string;
  order: number;
  source_col: string | null;
};

export type WorkflowStep = {
  done: boolean;
  detail: string;
};

export type WorkflowStatus = {
  batch_id: string;
  ticket_type: string | null;
  steps: {
    upload: WorkflowStep;
    ingest: WorkflowStep;
    map_columns: WorkflowStep;
    copy_to_target: WorkflowStep;
    apply_scope: WorkflowStep;
    enrich: WorkflowStep;
  };
};

export type CopyBatchResponse = {
  batch_id: string;
  ticket_type: string;
  raw_rows: number;
  tickets_copied: number;
  skipped_no_ticket_number: number;
};

export function getTargetColumns(): Promise<TargetColumn[]> {
  return requestJson<TargetColumn[]>("/mappings/target-columns");
}

export function getSavedMapping(ticketType: string): Promise<MappingRow[]> {
  const params = new URLSearchParams({ ticket_type: ticketType });
  return requestJson<MappingRow[]>(`/mappings?${params.toString()}`);
}

export function getSourceColumns(batchId: string): Promise<string[]> {
  const params = new URLSearchParams({ batch_id: batchId });
  return requestJson<string[]>(`/mappings/source-columns?${params.toString()}`);
}

export function getSuggestedMapping(ticketType: string, batchId: string): Promise<MappingRow[]> {
  const params = new URLSearchParams({ ticket_type: ticketType, batch_id: batchId });
  return requestJson<MappingRow[]>(`/mappings/suggest?${params.toString()}`);
}

export function saveMapping(
  ticketType: string,
  rows: { target_col: string; source_col: string | null }[]
): Promise<{ ticket_type: string; rows_saved: number }> {
  return requestJson("/mappings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticket_type: ticketType, rows }),
  });
}

export function seedDefaultMappings(): Promise<{ seeded?: number; skipped?: boolean }> {
  return requestJson("/mappings/seed-defaults", { method: "POST" });
}

export function copyBatchToTarget(
  projectId: string,
  batchId: string
): Promise<CopyBatchResponse> {
  return requestJson<CopyBatchResponse>("/mappings/copy-batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, batch_id: batchId }),
  });
}

export function getWorkflowStatus(batchId: string): Promise<WorkflowStatus> {
  return requestJson<WorkflowStatus>(`/uploads/batches/${batchId}/workflow-status`);
}
