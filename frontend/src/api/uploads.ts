import { apiBaseUrl, requestJson } from "./client";

export type UploadBatch = {
  id: string;
  project_id: string;
  month_key: string | null;
  period_type: string;
  snapshot_date: string | null;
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

export type UploadCreateResponse = {
  batch: UploadBatch;
  files: UploadedFile[];
};

export type BatchView = "active" | "history" | "all";

export function listBatches(projectId: string, view: BatchView): Promise<UploadBatch[]> {
  const params = new URLSearchParams({ project_id: projectId, view });
  return requestJson<UploadBatch[]>(`/uploads/batches?${params.toString()}`);
}

export function listBatchFiles(batchId: string): Promise<UploadedFile[]> {
  return requestJson<UploadedFile[]>(`/uploads/batches/${batchId}/files`);
}

export async function createUpload(formData: FormData): Promise<UploadCreateResponse> {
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
  return response.json() as Promise<UploadCreateResponse>;
}

export function deleteBatch(batchId: string): Promise<UploadBatch> {
  return requestJson<UploadBatch>(`/uploads/batches/${batchId}`, { method: "DELETE" });
}

export function archiveBatch(batchId: string): Promise<UploadBatch> {
  return requestJson<UploadBatch>(`/uploads/batches/${batchId}/archive`, { method: "POST" });
}
