import { apiBaseUrl, requestJson } from "./client";

export type UploadBatch = {
  id: string;
  project_id: string;
  batch_name: string;
  source_system: string | null;
  status: string;
  uploaded_by: string | null;
  file_count: number;
  total_size_bytes: number;
  description: string | null;
  ticket_type: string | null;
  uploaded_file_count: number | null;
  raw_row_count: number | null;
  normalized_at: string | null;
  archived_at: string | null;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
};

export type UploadedFile = {
  id: string;
  upload_batch_id: string;
  project_id: string;
  ticket_type: string;
  original_filename: string;
  saved_filename: string | null;
  storage_path: string;
  content_type: string | null;
  size_bytes: number;
  checksum_sha256: string | null;
  status: string;
  error_message: string | null;
  created_at: string;
  updated_at: string;
};

export type UploadResultItem = {
  filename: string;
  status: string;
  upload_batch_id: string | null;
  uploaded_file_id: string | null;
  batch_name: string | null;
  size_bytes: number | null;
  message: string | null;
};

export type UploadResponse = {
  project_id: string;
  ticket_type: string;
  files: UploadResultItem[];
  files_selected: number;
  files_uploaded: number;
  files_failed: number;
};

export type BatchView = "active" | "history" | "all";

export function listBatches(projectId: string, view: BatchView): Promise<UploadBatch[]> {
  const params = new URLSearchParams({ project_id: projectId, view });
  return requestJson<UploadBatch[]>(`/uploads/batches?${params.toString()}`);
}

export function listBatchFiles(batchId: string): Promise<UploadedFile[]> {
  return requestJson<UploadedFile[]>(`/uploads/batches/${batchId}/files`);
}

export async function createUpload(formData: FormData): Promise<UploadResponse> {
  const response = await fetch(`${apiBaseUrl}/uploads`, {
    method: "POST",
    body: formData,
  });
  if (!response.ok) {
    let detail = `Upload failed with HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      }
    } catch {
      /* ignore parse errors */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<UploadResponse>;
}

export function deleteBatch(batchId: string): Promise<UploadBatch> {
  return requestJson<UploadBatch>(`/uploads/batches/${batchId}`, { method: "DELETE" });
}

export function archiveBatch(batchId: string): Promise<UploadBatch> {
  return requestJson<UploadBatch>(`/uploads/batches/${batchId}/archive`, { method: "POST" });
}

export type IngestionJob = {
  id: string;
  upload_batch_id: string;
  uploaded_file_id: string | null;
  job_type: string;
  status: string;
  rows_total: number;
  rows_processed: number;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
};

export type BatchIngestResult = {
  upload_batch_id: string;
  jobs: IngestionJob[];
};

export type RowsByUploadedFile = {
  uploaded_file_id: string;
  original_filename: string;
  saved_filename: string | null;
  row_count: number;
};

export type ValidationSummary = {
  upload_batch_id: string;
  total_raw_rows: number;
  missing_ticket_id_count: number;
  missing_created_date_count: number;
  duplicate_ticket_id_count: number;
  duplicate_ticket_ids: Record<string, number>;
  exact_duplicate_row_count: number;
  detected_source_columns: string[];
  rows_by_uploaded_file: RowsByUploadedFile[];
  message: string | null;
};

export type RawRowPreview = {
  id: string;
  upload_batch_id: string;
  uploaded_file_id: string;
  ticket_type: string;
  row_number: number;
  source_filename: string | null;
  raw_ticket_number: string | null;
  raw_data: Record<string, unknown>;
  row_hash: string | null;
  created_at: string;
};

export type RawRowsPreview = {
  upload_batch_id: string;
  limit: number;
  rows: RawRowPreview[];
  message: string | null;
};

export type IntegrityCheck = {
  key: string;
  label: string;
  status: string;
  value: number;
  detail: string;
};

export type IntegrityReport = {
  upload_batch_id: string;
  overall_status: string;
  checks: IntegrityCheck[];
};

export function ingestFile(fileId: string): Promise<IngestionJob> {
  return requestJson<IngestionJob>(`/uploads/files/${fileId}/ingest`, { method: "POST" });
}

export function ingestBatch(batchId: string): Promise<BatchIngestResult> {
  return requestJson<BatchIngestResult>(`/uploads/batches/${batchId}/ingest`, { method: "POST" });
}

export type PendingIngestBatchResult = {
  upload_batch_id: string;
  batch_name: string;
  status: string;
  rows_processed: number;
  error: string | null;
};

export type PendingIngestResponse = {
  project_id: string;
  batches_processed: number;
  batches_succeeded: number;
  batches_failed: number;
  raw_rows_inserted: number;
  results: PendingIngestBatchResult[];
};

export function ingestPending(projectId: string): Promise<PendingIngestResponse> {
  const params = new URLSearchParams({ project_id: projectId });
  return requestJson<PendingIngestResponse>(`/uploads/ingest-pending?${params.toString()}`, {
    method: "POST",
  });
}

export function getValidationSummary(batchId: string): Promise<ValidationSummary> {
  return requestJson<ValidationSummary>(`/uploads/batches/${batchId}/validation-summary`);
}

export function getRawRowsPreview(batchId: string, limit = 5): Promise<RawRowsPreview> {
  return requestJson<RawRowsPreview>(
    `/uploads/batches/${batchId}/raw-rows/preview?limit=${limit}`
  );
}

export function getIntegrityReport(batchId: string): Promise<IntegrityReport> {
  return requestJson<IntegrityReport>(`/uploads/batches/${batchId}/integrity-report`);
}

export type XlsxSheetsResponse = {
  uploaded_file_id: string;
  original_filename: string;
  sheets: string[];
};

export function getXlsxSheets(fileId: string): Promise<XlsxSheetsResponse> {
  return requestJson<XlsxSheetsResponse>(`/uploads/files/${fileId}/sheets`);
}

export function reingestFile(fileId: string, sheetName?: string): Promise<IngestionJob> {
  return requestJson<IngestionJob>(`/uploads/files/${fileId}/reingest`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sheet_name: sheetName ?? null }),
  });
}
