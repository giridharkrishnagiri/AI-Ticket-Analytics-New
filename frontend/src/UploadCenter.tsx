import { useCallback, useEffect, useState } from "react";

import type { ProjectOption } from "./api/projects";
import {
  clearTicketsByType,
  runNormalization,
  type ClearTicketsResponse,
  type NormalizeResponse,
} from "./api/normalization";
import {
  applyScope,
  enrichTickets,
  getInventorySummary,
  scopeTemplateUrl,
  uploadCmdb,
  uploadScopeFile,
  type ApplyScopeResponse,
  type CiLoadResponse,
  type EnrichResponse,
  type InventorySummary,
  type ScopeLoadResponse,
} from "./api/inventory";
import {
  archiveBatch,
  createUpload,
  deleteBatch,
  getIntegrityReport,
  getRawRowsPreview,
  getValidationSummary,
  getXlsxSheets,
  ingestBatch,
  ingestFile,
  ingestPending,
  listBatchFiles,
  listBatches,
  reingestFile,
  type BatchView,
  type IntegrityReport,
  type RawRowsPreview,
  type UploadBatch,
  type UploadedFile,
  type ValidationSummary,
} from "./api/uploads";
import {
  copyBatchToTarget,
  getWorkflowStatus,
  type CopyBatchResponse,
  type WorkflowStatus,
} from "./api/mappings";
import { ColumnMappingPanel } from "./components/ColumnMappingPanel";
import { WorkflowStepper } from "./components/WorkflowStepper";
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

  // Sheet selection state for multi-sheet xlsx re-ingestion
  const [sheetFileId, setSheetFileId] = useState<string | null>(null);
  const [availableSheets, setAvailableSheets] = useState<string[]>([]);
  const [selectedSheet, setSelectedSheet] = useState<string>("");
  const [isLoadingSheets, setIsLoadingSheets] = useState(false);

  // CMDB / Application Inventory state
  const [cmdbFile, setCmdbFile] = useState<File | null>(null);
  const [cmdbFileKey, setCmdbFileKey] = useState(0);
  const [isCmdbUploading, setIsCmdbUploading] = useState(false);
  const [cmdbResult, setCmdbResult] = useState<CiLoadResponse | null>(null);

  // Scope file state
  const [scopeFile, setScopeFile] = useState<File | null>(null);
  const [scopeFileKey, setScopeFileKey] = useState(0);
  const [isScopeUploading, setIsScopeUploading] = useState(false);
  const [scopeResult, setScopeResult] = useState<ScopeLoadResponse | null>(null);

  // Apply scope / enrich state
  const [isApplyingScope, setIsApplyingScope] = useState(false);
  const [applyScopeResult, setApplyScopeResult] = useState<ApplyScopeResponse | null>(null);
  const [isEnriching, setIsEnriching] = useState(false);
  const [enrichResult, setEnrichResult] = useState<EnrichResponse | null>(null);

  const [inventorySummary, setInventorySummary] = useState<InventorySummary | null>(null);

  // Workflow / mapping state
  const [workflowStatus, setWorkflowStatus] = useState<WorkflowStatus | null>(null);
  const [isLoadingWorkflow, setIsLoadingWorkflow] = useState(false);
  const [isCopying, setIsCopying] = useState(false);
  const [copyResult, setCopyResult] = useState<CopyBatchResponse | null>(null);
  const [showMappingPanel, setShowMappingPanel] = useState(false);

  const refreshInventorySummary = useCallback(async () => {
    if (!projectId.trim()) {
      setInventorySummary(null);
      return;
    }
    try {
      setInventorySummary(await getInventorySummary(projectId.trim()));
    } catch {
      // non-critical — summary panel just stays empty
    }
  }, [projectId]);

  useEffect(() => {
    void refreshInventorySummary();
  }, [refreshInventorySummary]);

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
    setCopyResult(null);
    setWorkflowStatus(null);
    setShowMappingPanel(false);
    void refreshBatchFiles(batchId);
    void refreshWorkflowStatus(batchId);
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
    formData.append("batch_name", batchName.trim());
    Array.from(files).forEach((file) => formData.append("files", file));

    setIsUploading(true);
    try {
      const response = await createUpload(formData);
      const failedNote = response.files_failed > 0 ? `, ${response.files_failed} failed` : "";
      setMessage(
        `Uploaded ${response.files_uploaded} of ${response.files_selected} file(s) ` +
          `as separate batches${failedNote}.`
      );
      setFiles(null);
      setFileInputKey((key) => key + 1);
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleIngestPending() {
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    setError(null);
    setMessage(null);
    setIsIngesting(true);
    try {
      const result = await ingestPending(projectId.trim());
      const failedNote =
        result.batches_failed > 0 ? `, ${result.batches_failed} failed` : "";
      setMessage(
        `Ingested ${result.batches_succeeded} of ${result.batches_processed} pending batch(es), ` +
          `${result.raw_rows_inserted.toLocaleString()} raw rows${failedNote}.`
      );
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Ingestion failed");
    } finally {
      setIsIngesting(false);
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

  async function handleCmdbUpload() {
    setError(null);
    setMessage(null);
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    if (!cmdbFile) {
      setError("Select an xlsx file to upload.");
      return;
    }
    const formData = new FormData();
    formData.append("project_id", projectId.trim());
    formData.append("file", cmdbFile);

    setIsCmdbUploading(true);
    setCmdbResult(null);
    try {
      const result = await uploadCmdb(formData);
      setCmdbResult(result);
      setCmdbFile(null);
      setCmdbFileKey((k) => k + 1);
      await refreshInventorySummary();
      setMessage(
        `CMDB loaded: ${result.ci_rows_loaded.toLocaleString()} CIs` +
          (result.ci_rows_skipped_blank > 0
            ? ` (${result.ci_rows_skipped_blank.toLocaleString()} with blank CI name)`
            : "") +
          `. Upload the Assignment Group Scope file next.`
      );
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "CMDB upload failed");
    } finally {
      setIsCmdbUploading(false);
    }
  }

  async function handleScopeUpload() {
    setError(null);
    setMessage(null);
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    if (!scopeFile) {
      setError("Select a scope file (.xlsx or .csv).");
      return;
    }
    const formData = new FormData();
    formData.append("project_id", projectId.trim());
    formData.append("file", scopeFile);

    setIsScopeUploading(true);
    setScopeResult(null);
    try {
      const result = await uploadScopeFile(formData);
      setScopeResult(result);
      setScopeFile(null);
      setScopeFileKey((k) => k + 1);
      await refreshInventorySummary();
      setMessage(
        `Scope loaded: ${result.groups_loaded.toLocaleString()} groups ` +
          `(${result.groups_in_scope.toLocaleString()} in-scope, ` +
          `${result.groups_out_of_scope.toLocaleString()} out-of-scope). ` +
          `Run "Apply Scope" to propagate to tickets.`
      );
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Scope upload failed");
    } finally {
      setIsScopeUploading(false);
    }
  }

  async function handleApplyScope() {
    setError(null);
    setMessage(null);
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    setIsApplyingScope(true);
    setApplyScopeResult(null);
    try {
      const result = await applyScope(projectId.trim());
      setApplyScopeResult(result);
      await refreshInventorySummary();
      setMessage(
        `Scope applied: ${result.in_scope.toLocaleString()} tickets in-scope, ` +
          `${result.out_of_scope.toLocaleString()} out-of-scope.`
      );
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Apply scope failed");
    } finally {
      setIsApplyingScope(false);
    }
  }

  async function handleEnrichTickets() {
    setError(null);
    setMessage(null);
    if (!projectId.trim()) {
      setError("Select a customer / project first.");
      return;
    }
    setIsEnriching(true);
    setEnrichResult(null);
    try {
      const result = await enrichTickets(projectId.trim());
      setEnrichResult(result);
      await refreshInventorySummary();
      setMessage(
        `Enriched ${result.tickets_enriched.toLocaleString()} tickets from CMDB. ` +
          `${result.tickets_in_scope.toLocaleString()} currently in-scope.`
      );
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Enrichment failed");
    } finally {
      setIsEnriching(false);
    }
  }

  async function handleOpenSheetSelector(fileId: string) {
    setSheetFileId(fileId);
    setAvailableSheets([]);
    setSelectedSheet("");
    setIsLoadingSheets(true);
    try {
      const result = await getXlsxSheets(fileId);
      setAvailableSheets(result.sheets);
      if (result.sheets.length > 0) setSelectedSheet(result.sheets[0]);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not load sheets");
      setSheetFileId(null);
    } finally {
      setIsLoadingSheets(false);
    }
  }

  async function handleReingestWithSheet() {
    if (!sheetFileId || !selectedSheet) return;
    setError(null);
    setMessage(null);
    setIsIngesting(true);
    try {
      const job = await reingestFile(sheetFileId, selectedSheet);
      setMessage(
        `Re-ingested from sheet "${selectedSheet}": ${job.rows_processed.toLocaleString()} raw rows.`
      );
      setSheetFileId(null);
      setAvailableSheets([]);
      if (selectedBatchId) {
        await refreshBatchFiles(selectedBatchId);
        await refreshBatches();
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Re-ingestion failed");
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

  async function refreshWorkflowStatus(batchId: string) {
    setIsLoadingWorkflow(true);
    try {
      setWorkflowStatus(await getWorkflowStatus(batchId));
    } catch {
      // non-critical
    } finally {
      setIsLoadingWorkflow(false);
    }
  }

  async function handleCopyBatch() {
    if (!selectedBatchId || !projectId.trim()) return;
    setError(null);
    setMessage(null);
    setCopyResult(null);
    setIsCopying(true);
    try {
      const result = await copyBatchToTarget(projectId.trim(), selectedBatchId);
      setCopyResult(result);
      setMessage(
        `Copied ${result.tickets_copied.toLocaleString()} tickets to target ` +
          `(${result.skipped_no_ticket_number} skipped — no ticket number).`
      );
      await refreshWorkflowStatus(selectedBatchId);
      await refreshBatches();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Copy to target failed");
    } finally {
      setIsCopying(false);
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
            <span>Batch Name</span>
            <input
              value={batchName}
              onChange={(event) => setBatchName(event.target.value)}
              placeholder="e.g. Jan25-May26 IM"
            />
            <span className="helper-text">
              Each file becomes its own batch named "&lt;file name&gt; - &lt;batch name&gt;".
            </span>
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
            <p className="label">CMDB / App Inventory</p>
            <h2>Application Inventory &amp; Scope</h2>
          </div>
        </div>

        {inventorySummary && (inventorySummary.total_ci > 0 || inventorySummary.total_groups > 0) ? (
          <div className="summary-block" style={{ marginBottom: 20 }}>
            <p className="label" style={{ marginBottom: 8 }}>Current Status</p>
            <div className="summary-grid">
              <div className="info-card">
                <p className="label">CIs Loaded</p>
                <strong>{inventorySummary.total_ci.toLocaleString()}</strong>
              </div>
              <div className="info-card">
                <p className="label">Scope Groups</p>
                <strong>{inventorySummary.total_groups.toLocaleString()}</strong>
              </div>
              <div className="info-card">
                <p className="label">In-Scope Groups</p>
                <strong>{inventorySummary.in_scope_groups.toLocaleString()}</strong>
              </div>
              <div className="info-card">
                <p className="label">Out-of-Scope Groups</p>
                <strong>{inventorySummary.out_of_scope_groups.toLocaleString()}</strong>
              </div>
              <div className="info-card">
                <p className="label">Tickets Enriched</p>
                <strong>{inventorySummary.tickets_enriched.toLocaleString()}</strong>
              </div>
              <div className="info-card">
                <p className="label">In-Scope Tickets</p>
                <strong>{inventorySummary.tickets_in_scope.toLocaleString()}</strong>
              </div>
            </div>
          </div>
        ) : null}

        {/* Step 1: Upload CMDB */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16, marginBottom: 20 }}>
          <p className="label" style={{ marginBottom: 10 }}>Step 1 — Upload CMDB / App Inventory</p>
          <div className="form-grid">
            <label className="field">
              <span>CMDB File (.xlsx)</span>
              <input
                key={cmdbFileKey}
                type="file"
                accept=".xlsx"
                onChange={(e) => setCmdbFile(e.target.files?.[0] ?? null)}
              />
              <span className="helper-text">
                Two-row header: row 1 = column numbers, row 2 = column names.
              </span>
            </label>
          </div>
          <div className="action-row">
            <button
              className="primary-button"
              type="button"
              onClick={() => void handleCmdbUpload()}
              disabled={isCmdbUploading || !cmdbFile || !projectId.trim()}
            >
              {isCmdbUploading ? "Processing…" : "Upload CMDB"}
            </button>
            {!projectId.trim() ? (
              <span className="helper-text" style={{ alignSelf: "center" }}>
                Select a customer / project at the top of the page first.
              </span>
            ) : null}
          </div>
        </div>

        {/* Step 2: Upload Assignment Group Scope */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16, marginBottom: 20 }}>
          <p className="label" style={{ marginBottom: 10 }}>Step 2 — Upload Assignment Group Scope</p>
          <div className="form-grid">
            <label className="field">
              <span>Scope File (.xlsx or .csv)</span>
              <input
                key={scopeFileKey}
                type="file"
                accept=".xlsx,.csv"
                onChange={(e) => setScopeFile(e.target.files?.[0] ?? null)}
              />
              <span className="helper-text">
                Columns: Assignment Group | Functional Track | In Scope (Yes / No).{" "}
                <a href={scopeTemplateUrl} download className="link-button" style={{ padding: 0 }}>
                  Download template
                </a>
              </span>
            </label>
          </div>
          <div className="action-row">
            <button
              className="primary-button"
              type="button"
              onClick={() => void handleScopeUpload()}
              disabled={isScopeUploading || !scopeFile || !projectId.trim()}
            >
              {isScopeUploading ? "Processing…" : "Upload Scope"}
            </button>
          </div>
        </div>

        {/* Step 3: Apply Scope & Enrich */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16 }}>
          <p className="label" style={{ marginBottom: 10 }}>Step 3 — Apply Scope &amp; Enrich Tickets</p>
          <div className="action-row">
            <button
              className="primary-button"
              type="button"
              onClick={() => void handleApplyScope()}
              disabled={isApplyingScope || !projectId.trim()}
            >
              {isApplyingScope ? "Applying…" : "Apply Scope"}
            </button>
            <button
              className="primary-button"
              type="button"
              onClick={() => void handleEnrichTickets()}
              disabled={isEnriching || !projectId.trim()}
              style={{ background: "var(--teal)" }}
            >
              {isEnriching ? "Enriching…" : "Enrich Tickets from CMDB"}
            </button>
          </div>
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
              className="primary-button"
              type="button"
              onClick={() => void handleIngestPending()}
              disabled={isIngesting || !projectId.trim()}
            >
              {isIngesting ? "Ingesting..." : "Ingest All Pending"}
            </button>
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
                <th>Status</th>
                <th>Files</th>
                <th>Raw Rows</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {batches.length === 0 ? (
                <tr>
                  <td colSpan={6}>No batches for this view.</td>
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

          {/* Workflow stepper */}
          {workflowStatus && !isLoadingWorkflow ? (
            <div style={{ marginBottom: 24 }}>
              <WorkflowStepper status={workflowStatus} />
            </div>
          ) : isLoadingWorkflow ? (
            <div className="col-mapping-panel__loading">Loading workflow status…</div>
          ) : null}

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
                    <>
                      <tr key={file.id}>
                        <td>{file.original_filename}</td>
                        <td>{file.ticket_type}</td>
                        <td>{formatBytes(file.size_bytes)}</td>
                        <td>{file.status}</td>
                        <td className="action-cell">
                          <button
                            type="button"
                            className="link-button"
                            disabled={isIngesting}
                            onClick={() => void handleIngestFile(file.id)}
                          >
                            Ingest
                          </button>
                          {file.original_filename.toLowerCase().endsWith(".xlsx") ? (
                            <button
                              type="button"
                              className="link-button"
                              disabled={isIngesting || isLoadingSheets}
                              onClick={() => {
                                if (sheetFileId === file.id) {
                                  setSheetFileId(null);
                                } else {
                                  void handleOpenSheetSelector(file.id);
                                }
                              }}
                            >
                              {sheetFileId === file.id ? "Cancel" : "Select Sheet"}
                            </button>
                          ) : null}
                        </td>
                      </tr>
                      {sheetFileId === file.id ? (
                        <tr key={`${file.id}-sheets`}>
                          <td colSpan={5}>
                            <div className="sheet-selector">
                              {isLoadingSheets ? (
                                <span>Loading worksheets…</span>
                              ) : availableSheets.length === 0 ? (
                                <span>No worksheets found.</span>
                              ) : (
                                <>
                                  <span className="label">Worksheet:</span>
                                  <select
                                    value={selectedSheet}
                                    onChange={(e) => setSelectedSheet(e.target.value)}
                                  >
                                    {availableSheets.map((sheet) => (
                                      <option key={sheet} value={sheet}>
                                        {sheet}
                                      </option>
                                    ))}
                                  </select>
                                  <button
                                    type="button"
                                    className="primary-button"
                                    disabled={isIngesting || !selectedSheet}
                                    onClick={() => void handleReingestWithSheet()}
                                  >
                                    {isIngesting ? "Re-ingesting…" : "Re-ingest from Sheet"}
                                  </button>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </>
                  ))
                )}
              </tbody>
            </table>
          </div>
          {/* Map Columns + Copy to Target */}
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16, marginTop: 16 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
              <p className="label" style={{ margin: 0 }}>Map Source to Target Columns</p>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setShowMappingPanel((v) => !v)}
              >
                {showMappingPanel ? "Hide Mapping" : "Show / Edit Mapping"}
              </button>
            </div>

            {showMappingPanel && selectedBatch.ticket_type ? (
              <ColumnMappingPanel
                ticketType={selectedBatch.ticket_type}
                batchId={selectedBatch.id}
                onSaved={() =>
                  selectedBatchId ? void refreshWorkflowStatus(selectedBatchId) : undefined
                }
              />
            ) : showMappingPanel && !selectedBatch.ticket_type ? (
              <p className="error-text">This batch has no ticket type set — cannot load mapping.</p>
            ) : null}

            <div className="action-row" style={{ marginTop: 16 }}>
              <button
                className="primary-button"
                type="button"
                onClick={() => void handleCopyBatch()}
                disabled={isCopying || !projectId.trim()}
              >
                {isCopying ? "Copying…" : "Copy to Target"}
              </button>
              {copyResult && (
                <span className="success-text" style={{ alignSelf: "center" }}>
                  {copyResult.tickets_copied.toLocaleString()} tickets copied
                  {copyResult.skipped_no_ticket_number > 0
                    ? ` (${copyResult.skipped_no_ticket_number} skipped)`
                    : ""}
                </span>
              )}
            </div>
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
