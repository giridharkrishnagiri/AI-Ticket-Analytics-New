import { useCallback, useEffect, useState } from "react";

import type { ProjectOption } from "./api/projects";
import {
  archiveBatch,
  createUpload,
  deleteBatch,
  getIntegrityReport,
  getRawRowsPreview,
  getValidationSummary,
  ingestBatch,
  ingestFile,
  listBatchFiles,
  listBatches,
  type BatchView,
  type IntegrityReport,
  type RawRowsPreview,
  type UploadBatch,
  type UploadedFile,
  type ValidationSummary,
} from "./api/uploads";
import CustomerSelector from "./CustomerSelector";

const TICKET_TYPES = [
  { value: "INCIDENT", label: "Incident" },
  { value: "SERVICE_CATALOG_TASK", label: "Service Catalog Task" },
  { value: "PROBLEM", label: "Problem" },
  { value: "CHANGE", label: "Change" },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function checkClass(status: string): string {
  if (status === "pass") return "pill pill-ok";
  if (status === "fail") return "pill pill-error";
  return "pill pill-warn";
}

function UploadCenter() {
  const [projectId, setProjectId] = useState("");
  const [, setSelectedProject] = useState<ProjectOption | null>(null);
  const [ticketType, setTicketType] = useState("INCIDENT");
  const [periodType, setPeriodType] = useState("MONTHLY");
  const [monthKey, setMonthKey] = useState("");
  const [snapshotDate, setSnapshotDate] = useState("");
  const [batchName, setBatchName] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);

  const [view, setView] = useState<BatchView>("active");
  const [batches, setBatches] = useState<UploadBatch[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [batchFiles, setBatchFiles] = useState<UploadedFile[]>([]);

  const [validation, setValidation] = useState<ValidationSummary | null>(null);
  const [integrity, setIntegrity] = useState<IntegrityReport | null>(null);
  const [preview, setPreview] = useState<RawRowsPreview | null>(null);

  const [isUploading, setIsUploading] = useState(false);
  const [isLoadingBatches, setIsLoadingBatches] = useState(false);
  const [isIngesting, setIsIngesting] = useState(false);
  const [isCheckingIntegrity, setIsCheckingIntegrity] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshBatches = useCallback(async () => {
    if (!projectId.trim()) {
      setBatches([]);
      return;
    }
    setIsLoadingBatches(true);
    try {
      setBatches(await listBatches(projectId.trim(), view));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to load batches");
    } finally {
      setIsLoadingBatches(false);
    }
  }, [projectId, view]);

  useEffect(() => {
    void refreshBatches();
  }, [refreshBatches]);

  const refreshBatchFiles = useCallback(async (batchId: string) => {
    try {
      setBatchFiles(await listBatchFiles(batchId));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to load files");
    }
  }, []);

  function handleSelectBatch(batchId: string) {
    setSelectedBatchId(batchId);
    setValidation(null);
    setIntegrity(null);
    setPreview(null);
    void refreshBatchFiles(batchId);
  }

  async function handleUpload() {
    setError(null);
    setMessage(null);
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    if (!batchName.trim()) {
      setError("Enter a batch name.");
      return;
    }
    if (!files || files.length === 0) {
      setError("Select at least one CSV or XLSX file.");
      return;
    }

    const formData = new FormData();
    formData.append("project_id", projectId.trim());
    formData.append("ticket_type", ticketType);
    formData.append("period_type", periodType);
    formData.append("batch_name", batchName.trim());
    if (periodType === "MONTHLY") {
      formData.append("month_key", monthKey.trim());
    } else if (snapshotDate.trim()) {
      formData.append("snapshot_date", snapshotDate.trim());
    }
    Array.from(files).forEach((file) => formData.append("files", file));

    setIsUploading(true);
    try {
      const response = await createUpload(formData);
      setMessage(
        `Uploaded ${response.files.length} file(s) into batch "${response.batch.batch_name}".`
      );
      setBatchName("");
      setFiles(null);
      setFileInputKey((key) => key + 1);
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleIngestBatch() {
    if (!selectedBatchId) return;
    setError(null);
    setMessage(null);
    setIsIngesting(true);
    try {
      const result = await ingestBatch(selectedBatchId);
      const rows = result.jobs.reduce((total, job) => total + job.rows_processed, 0);
      setMessage(`Ingested ${result.jobs.length} file(s), ${rows.toLocaleString()} raw rows.`);
      await refreshBatchFiles(selectedBatchId);
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Ingestion failed");
    } finally {
      setIsIngesting(false);
    }
  }

  async function handleIngestFile(fileId: string) {
    setError(null);
    setMessage(null);
    setIsIngesting(true);
    try {
      const job = await ingestFile(fileId);
      setMessage(`Ingested file: ${job.rows_processed.toLocaleString()} raw rows.`);
      if (selectedBatchId) {
        await refreshBatchFiles(selectedBatchId);
        await refreshBatches();
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Ingestion failed");
    } finally {
      setIsIngesting(false);
    }
  }

  async function handleRunIntegrity() {
    if (!selectedBatchId) return;
    setError(null);
    setMessage(null);
    setIsCheckingIntegrity(true);
    try {
      const [summary, report, previewRows] = await Promise.all([
        getValidationSummary(selectedBatchId),
        getIntegrityReport(selectedBatchId),
        getRawRowsPreview(selectedBatchId, 5),
      ]);
      setValidation(summary);
      setIntegrity(report);
      setPreview(previewRows);
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "Integrity checks failed"
      );
    } finally {
      setIsCheckingIntegrity(false);
    }
  }

  async function handleDelete(batchId: string) {
    if (!window.confirm("Delete this staging batch? Uploaded files on disk are kept.")) return;
    try {
      await deleteBatch(batchId);
      setMessage("Batch deleted from the active worklist.");
      if (selectedBatchId === batchId) {
        setSelectedBatchId(null);
        setBatchFiles([]);
      }
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Delete failed");
    }
  }

  async function handleArchive(batchId: string) {
    try {
      await archiveBatch(batchId);
      setMessage("Batch archived.");
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Archive failed");
    }
  }

  const selectedBatch = batches.find((batch) => batch.id === selectedBatchId) ?? null;

  return (
    <section className="stack">
      <div className="panel">
        <div className="panel-heading">
          <div>
            <p className="label">Upload Center</p>
            <h2>Upload Ticket Extracts</h2>
          </div>
        </div>

        <div className="form-grid">
          <CustomerSelector
            projectId={projectId}
            onProjectIdChange={setProjectId}
            onProjectChange={setSelectedProject}
          />
          <label className="field">
            <span>Ticket Type</span>
            <select value={ticketType} onChange={(event) => setTicketType(event.target.value)}>
              {TICKET_TYPES.map((type) => (
                <option key={type.value} value={type.value}>
                  {type.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Period Type</span>
            <select value={periodType} onChange={(event) => setPeriodType(event.target.value)}>
              <option value="MONTHLY">Monthly</option>
              <option value="SNAPSHOT">Snapshot</option>
            </select>
          </label>
          {periodType === "MONTHLY" ? (
            <label className="field">
              <span>Month (YYYY-MM)</span>
              <input
                type="month"
                value={monthKey}
                onChange={(event) => setMonthKey(event.target.value)}
              />
            </label>
          ) : (
            <label className="field">
              <span>Snapshot Date</span>
              <input
                type="date"
                value={snapshotDate}
                onChange={(event) => setSnapshotDate(event.target.value)}
              />
            </label>
          )}
          <label className="field">
            <span>Batch Name</span>
            <input
              value={batchName}
              onChange={(event) => setBatchName(event.target.value)}
              placeholder="e.g. June 2026 Incidents"
            />
          </label>
          <label className="field">
            <span>Files (.csv / .xlsx)</span>
            <input
              key={fileInputKey}
              type="file"
              accept=".csv,.xlsx"
              multiple
              onChange={(event) => setFiles(event.target.files)}
            />
          </label>
        </div>

        <div className="action-row">
          <button
            className="primary-button"
            type="button"
            onClick={() => void handleUpload()}
            disabled={isUploading}
          >
            {isUploading ? "Uploading..." : "Upload Files"}
          </button>
        </div>

        <div className="message-stack" role="status" aria-live="polite">
          {message ? <p className="success-text">{message}</p> : null}
          {error ? <p className="error-text">{error}</p> : null}
        </div>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <div>
            <p className="label">Batches</p>
            <h2>Upload Batches</h2>
          </div>
          <div className="panel-actions">
            <select value={view} onChange={(event) => setView(event.target.value as BatchView)}>
              <option value="active">Active</option>
              <option value="history">History</option>
              <option value="all">All</option>
            </select>
            <button
              className="secondary-button"
              type="button"
              onClick={() => void refreshBatches()}
              disabled={isLoadingBatches}
            >
              {isLoadingBatches ? "Loading..." : "Refresh"}
            </button>
          </div>
        </div>

        <div className="table-scroll">
          <table className="details-table">
            <thead>
              <tr>
                <th>Batch</th>
                <th>Type</th>
                <th>Period</th>
                <th>Status</th>
                <th>Files</th>
                <th>Raw Rows</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {batches.length === 0 ? (
                <tr>
                  <td colSpan={7}>No batches for this view.</td>
                </tr>
              ) : (
                batches.map((batch) => (
                  <tr
                    key={batch.id}
                    className={selectedBatchId === batch.id ? "row-selected" : undefined}
                    onClick={() => handleSelectBatch(batch.id)}
                  >
                    <td>{batch.batch_name}</td>
                    <td>{batch.ticket_type ?? "—"}</td>
                    <td>{batch.month_key ?? batch.snapshot_date ?? batch.period_type}</td>
                    <td>{batch.status}</td>
                    <td>{batch.uploaded_file_count ?? batch.file_count}</td>
                    <td>{batch.raw_row_count ?? 0}</td>
                    <td className="action-cell">
                      <button
                        type="button"
                        className="link-button"
                        onClick={(event) => {
                          event.stopPropagation();
                          void handleArchive(batch.id);
                        }}
                      >
                        Archive
                      </button>
                      <button
                        type="button"
                        className="link-button danger"
                        onClick={(event) => {
                          event.stopPropagation();
                          void handleDelete(batch.id);
                        }}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {selectedBatch ? (
        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="label">Selected Batch</p>
              <h2>{selectedBatch.batch_name}</h2>
            </div>
            <div className="panel-actions">
              <button
                className="primary-button"
                type="button"
                onClick={() => void handleIngestBatch()}
                disabled={isIngesting}
              >
                {isIngesting ? "Ingesting..." : "Ingest All Files"}
              </button>
            </div>
          </div>

          <div className="table-scroll">
            <table className="details-table">
              <thead>
                <tr>
                  <th>Filename</th>
                  <th>Type</th>
                  <th>Size</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {batchFiles.length === 0 ? (
                  <tr>
                    <td colSpan={5}>No files in this batch.</td>
                  </tr>
                ) : (
                  batchFiles.map((file) => (
                    <tr key={file.id}>
                      <td>{file.original_filename}</td>
                      <td>{file.ticket_type}</td>
                      <td>{formatBytes(file.size_bytes)}</td>
                      <td>{file.status}</td>
                      <td>
                        <button
                          type="button"
                          className="link-button"
                          disabled={isIngesting}
                          onClick={() => void handleIngestFile(file.id)}
                        >
                          Ingest
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {selectedBatch ? (
        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="label">Data Integrity</p>
              <h2>Checks &amp; Verification</h2>
            </div>
            <div className="panel-actions">
              <button
                className="secondary-button"
                type="button"
                onClick={() => void handleRunIntegrity()}
                disabled={isCheckingIntegrity}
              >
                {isCheckingIntegrity ? "Running..." : "Run Integrity Checks"}
              </button>
            </div>
          </div>

          {integrity ? (
            <div className="summary-block">
              <p>
                Overall:{" "}
                <span className={checkClass(integrity.overall_status)}>
                  {integrity.overall_status.toUpperCase()}
                </span>
              </p>
              <div className="table-scroll">
                <table className="details-table">
                  <thead>
                    <tr>
                      <th>Check</th>
                      <th>Status</th>
                      <th>Value</th>
                      <th>Detail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {integrity.checks.map((check) => (
                      <tr key={check.key}>
                        <td>{check.label}</td>
                        <td>
                          <span className={checkClass(check.status)}>{check.status}</span>
                        </td>
                        <td>{check.value.toLocaleString()}</td>
                        <td>{check.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {validation ? (
            <div className="summary-block">
              <div className="summary-grid">
                <div className="info-card">
                  <p className="label">Total Raw Rows</p>
                  <strong>{validation.total_raw_rows.toLocaleString()}</strong>
                </div>
                <div className="info-card">
                  <p className="label">Missing Ticket ID</p>
                  <strong>{validation.missing_ticket_id_count.toLocaleString()}</strong>
                </div>
                <div className="info-card">
                  <p className="label">Missing Created Date</p>
                  <strong>{validation.missing_created_date_count.toLocaleString()}</strong>
                </div>
                <div className="info-card">
                  <p className="label">Duplicate Ticket IDs</p>
                  <strong>{validation.duplicate_ticket_id_count.toLocaleString()}</strong>
                </div>
                <div className="info-card">
                  <p className="label">Exact Duplicate Rows</p>
                  <strong>{validation.exact_duplicate_row_count.toLocaleString()}</strong>
                </div>
                <div className="info-card">
                  <p className="label">Source Columns</p>
                  <strong>{validation.detected_source_columns.length.toLocaleString()}</strong>
                </div>
              </div>

              <p className="label">Rows by File</p>
              <div className="table-scroll">
                <table className="details-table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Raw Rows</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validation.rows_by_uploaded_file.map((row) => (
                      <tr key={row.uploaded_file_id}>
                        <td>{row.original_filename}</td>
                        <td>{row.row_count.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {preview && preview.rows.length > 0 ? (
            <div className="summary-block">
              <p className="label">Raw Row Preview (first {preview.rows.length})</p>
              <div className="table-scroll">
                <table className="details-table">
                  <thead>
                    <tr>
                      <th>Row #</th>
                      <th>Ticket #</th>
                      <th>File</th>
                      <th>Columns</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row) => (
                      <tr key={row.id}>
                        <td>{row.row_number}</td>
                        <td>{row.raw_ticket_number ?? "—"}</td>
                        <td>{row.source_filename ?? "—"}</td>
                        <td>{Object.keys(row.raw_data).length}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export default UploadCenter;
