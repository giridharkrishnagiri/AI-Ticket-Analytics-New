from __future__ import annotations

from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import IngestionJob, Project, Ticket, TicketRawRow, UploadBatch, UploadedFile
from app.models.column_mapping import ColumnMapping
from app.schemas.upload import (
    BatchIngestResponse,
    IngestionJobResponse,
    IntegrityReportResponse,
    PendingIngestBatchResult,
    PendingIngestResponse,
    RawRowPreviewItem,
    RawRowsPreviewResponse,
    ReingestFileRequest,
    RowsByUploadedFileResponse,
    UploadBatchResponse,
    UploadedFileResponse,
    UploadResponse,
    UploadResultItem,
    ValidationSummaryResponse,
    XlsxSheetsResponse,
)
from app.services.ingestion import (
    IngestionError,
    IngestionJobAlreadyRunningError,
    UnsupportedIngestionFileTypeError,
    build_validation_summary,
    ingest_upload_batch,
    ingest_uploaded_file,
    list_xlsx_sheets,
    pending_ingest_batch_ids,
)
from app.services.integrity import build_integrity_report
from app.services.upload_lifecycle import (
    BATCH_STATUS_ARCHIVED,
    BATCH_STATUS_DELETED,
    BATCH_STATUS_UPLOADED,
    HIDDEN_STATUSES,
    HISTORY_STATUSES,
    utc_now,
)
from app.services.upload_storage import is_allowed_upload_filename, save_upload_file

router = APIRouter(prefix="/uploads", tags=["uploads"])
DbSession = Annotated[Session, Depends(get_db)]

ALLOWED_TICKET_TYPES = {"INCIDENT", "SERVICE_CATALOG_TASK", "PROBLEM", "CHANGE"}


def _normalize_ticket_type(value: str) -> str:
    normalized = value.strip().upper()
    if normalized not in ALLOWED_TICKET_TYPES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported ticket_type '{value}'. "
                f"Use one of: {', '.join(sorted(ALLOWED_TICKET_TYPES))}."
            ),
        )
    return normalized


def build_per_file_batch_name(filename: str, batch_name: str) -> str:
    """Bulk upload names each batch "<file name> - <batch name>"."""
    file_stem = Path(filename).stem.strip() or "file"
    base = batch_name.strip()
    combined = f"{file_stem} - {base}" if base else file_stem
    return combined[:255]


def unique_upload_batch_name(db: Session, project_id: UUID, candidate: str) -> str:
    candidate = candidate[:255]
    existing = set(
        db.scalars(
            select(UploadBatch.batch_name).where(UploadBatch.project_id == project_id)
        ).all()
    )
    if candidate not in existing:
        return candidate
    index = 2
    while True:
        suffix = f" ({index})"
        name = f"{candidate[: 255 - len(suffix)]}{suffix}"
        if name not in existing:
            return name
        index += 1


def _batch_ticket_type(db: Session, upload_batch_id: UUID) -> str | None:
    return db.scalar(
        select(UploadedFile.ticket_type)
        .where(UploadedFile.upload_batch_id == upload_batch_id)
        .order_by(UploadedFile.created_at.asc())
        .limit(1)
    )


def _build_batch_response(db: Session, batch: UploadBatch) -> UploadBatchResponse:
    uploaded_file_count = int(
        db.scalar(
            select(func.count(UploadedFile.id)).where(
                UploadedFile.upload_batch_id == batch.id
            )
        )
        or 0
    )
    raw_row_count = int(
        db.scalar(
            select(func.count(TicketRawRow.id)).where(
                TicketRawRow.upload_batch_id == batch.id
            )
        )
        or 0
    )
    response = UploadBatchResponse.model_validate(batch)
    response.ticket_type = _batch_ticket_type(db, batch.id)
    response.uploaded_file_count = uploaded_file_count
    response.raw_row_count = raw_row_count
    return response


def _get_batch_or_404(db: Session, upload_batch_id: UUID) -> UploadBatch:
    batch = db.get(UploadBatch, upload_batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Upload batch was not found.")
    return batch


@router.post("", response_model=UploadResponse)
async def create_upload(
    db: DbSession,
    project_id: Annotated[UUID, Form()],
    ticket_type: Annotated[str, Form()],
    batch_name: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
    source_system: Annotated[str | None, Form()] = None,
    uploaded_by: Annotated[str | None, Form()] = None,
) -> UploadResponse:
    """Store uploaded files as one upload batch per file.

    Each batch is named "<file name> - <batch name>" so every file is an
    independently re-processable unit in upload history.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    normalized_ticket_type = _normalize_ticket_type(ticket_type)
    base_batch_name = batch_name.strip()
    if not base_batch_name:
        raise HTTPException(status_code=422, detail="batch_name is required.")
    if not files:
        raise HTTPException(status_code=422, detail="Select at least one file to upload.")

    results: list[UploadResultItem] = []
    for index, upload_file in enumerate(files, start=1):
        original_filename = upload_file.filename or f"upload-{index}"
        if not is_allowed_upload_filename(upload_file.filename):
            results.append(
                UploadResultItem(
                    filename=original_filename,
                    status="FAILED_UPLOAD",
                    message="Only .csv and .xlsx files are supported.",
                )
            )
            await upload_file.close()
            continue

        per_file_batch_name = unique_upload_batch_name(
            db,
            project_id,
            build_per_file_batch_name(original_filename, base_batch_name),
        )

        saved_path: Path | None = None
        try:
            batch = UploadBatch(
                project_id=project_id,
                batch_name=per_file_batch_name,
                source_system=source_system,
                status=BATCH_STATUS_UPLOADED,
                uploaded_by=uploaded_by,
            )
            db.add(batch)
            db.flush()

            saved = await save_upload_file(batch.id, upload_file)
            saved_path = saved.storage_path
            uploaded_file = UploadedFile(
                upload_batch_id=batch.id,
                project_id=project_id,
                ticket_type=normalized_ticket_type,
                original_filename=saved.original_filename,
                saved_filename=saved.saved_filename,
                storage_path=str(saved.storage_path),
                content_type=saved.content_type,
                size_bytes=saved.size_bytes,
                checksum_sha256=saved.checksum_sha256,
                status="stored",
            )
            db.add(uploaded_file)
            db.flush()

            batch.file_count = 1
            batch.total_size_bytes = saved.size_bytes
            db.commit()

            results.append(
                UploadResultItem(
                    filename=saved.original_filename,
                    status="UPLOADED",
                    upload_batch_id=batch.id,
                    uploaded_file_id=uploaded_file.id,
                    batch_name=per_file_batch_name,
                    size_bytes=saved.size_bytes,
                )
            )
        except Exception as exc:  # noqa: BLE001 - report per-file failure, continue
            db.rollback()
            if saved_path is not None:
                saved_path.unlink(missing_ok=True)
            results.append(
                UploadResultItem(
                    filename=original_filename,
                    status="FAILED_UPLOAD",
                    message=f"Upload failed: {exc}",
                )
            )
        finally:
            await upload_file.close()

    files_uploaded = sum(1 for result in results if result.status == "UPLOADED")
    return UploadResponse(
        project_id=project_id,
        ticket_type=normalized_ticket_type,
        files=results,
        files_selected=len(files),
        files_uploaded=files_uploaded,
        files_failed=len(files) - files_uploaded,
    )


@router.get("/batches", response_model=list[UploadBatchResponse])
def list_batches(
    db: DbSession,
    project_id: Annotated[UUID, Query()],
    view: Annotated[str, Query()] = "active",
) -> list[UploadBatchResponse]:
    normalized_view = view.strip().lower()
    statement = select(UploadBatch).where(UploadBatch.project_id == project_id)
    if normalized_view == "active":
        statement = statement.where(
            UploadBatch.status.not_in(HISTORY_STATUSES | HIDDEN_STATUSES)
        )
    elif normalized_view == "history":
        statement = statement.where(UploadBatch.status.in_(HISTORY_STATUSES))
    elif normalized_view == "all":
        statement = statement.where(UploadBatch.status.not_in(HIDDEN_STATUSES))
    else:
        raise HTTPException(
            status_code=422,
            detail="view must be one of: active, history, all.",
        )
    statement = statement.order_by(UploadBatch.created_at.desc())
    batches = list(db.scalars(statement).all())
    return [_build_batch_response(db, batch) for batch in batches]


@router.get("/batches/{upload_batch_id}/files", response_model=list[UploadedFileResponse])
def list_batch_files(
    db: DbSession,
    upload_batch_id: UUID,
) -> list[UploadedFileResponse]:
    _get_batch_or_404(db, upload_batch_id)
    files = db.scalars(
        select(UploadedFile)
        .where(UploadedFile.upload_batch_id == upload_batch_id)
        .order_by(UploadedFile.created_at.asc())
    ).all()
    return [UploadedFileResponse.model_validate(f) for f in files]


@router.delete("/batches/{upload_batch_id}")
def delete_batch(
    db: DbSession,
    upload_batch_id: UUID,
) -> dict:
    """Physically delete a batch and all its data (tickets, raw rows, files).

    Cascade FKs handle the child rows. Raw files on disk are kept.
    """
    batch = _get_batch_or_404(db, upload_batch_id)
    batch_name = batch.batch_name
    db.delete(batch)
    db.commit()
    return {"deleted": True, "batch_name": batch_name, "id": str(upload_batch_id)}


@router.post("/batches/{upload_batch_id}/archive", response_model=UploadBatchResponse)
def archive_batch(
    db: DbSession,
    upload_batch_id: UUID,
) -> UploadBatchResponse:
    batch = _get_batch_or_404(db, upload_batch_id)
    batch.status = BATCH_STATUS_ARCHIVED
    batch.archived_at = utc_now()
    db.commit()
    db.refresh(batch)
    return _build_batch_response(db, batch)


@router.post("/files/{uploaded_file_id}/ingest", response_model=IngestionJobResponse)
def ingest_file(
    db: DbSession,
    uploaded_file_id: UUID,
) -> IngestionJobResponse:
    try:
        job = ingest_uploaded_file(db, uploaded_file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IngestionJobAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return IngestionJobResponse.model_validate(job)


@router.post("/batches/{upload_batch_id}/ingest", response_model=BatchIngestResponse)
def ingest_batch(
    db: DbSession,
    upload_batch_id: UUID,
) -> BatchIngestResponse:
    _get_batch_or_404(db, upload_batch_id)
    try:
        jobs = ingest_upload_batch(db, upload_batch_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BatchIngestResponse(
        upload_batch_id=upload_batch_id,
        jobs=[IngestionJobResponse.model_validate(job) for job in jobs],
    )


@router.post("/ingest-pending", response_model=PendingIngestResponse)
def ingest_pending_batches(
    db: DbSession,
    project_id: Annotated[UUID, Query()],
) -> PendingIngestResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    batch_ids = pending_ingest_batch_ids(db, project_id)
    results: list[PendingIngestBatchResult] = []
    raw_rows_inserted = 0
    succeeded = 0
    failed = 0

    for batch_id in batch_ids:
        batch = db.get(UploadBatch, batch_id)
        batch_name = batch.batch_name if batch is not None else str(batch_id)
        try:
            jobs = ingest_upload_batch(db, batch_id)
            rows = sum(job.rows_processed for job in jobs)
            raw_rows_inserted += rows
            succeeded += 1
            results.append(
                PendingIngestBatchResult(
                    upload_batch_id=batch_id,
                    batch_name=batch_name,
                    status="INGESTED",
                    rows_processed=rows,
                )
            )
        except (IngestionError, FileNotFoundError) as exc:
            failed += 1
            results.append(
                PendingIngestBatchResult(
                    upload_batch_id=batch_id,
                    batch_name=batch_name,
                    status="FAILED",
                    rows_processed=0,
                    error=str(exc),
                )
            )

    return PendingIngestResponse(
        project_id=project_id,
        batches_processed=len(batch_ids),
        batches_succeeded=succeeded,
        batches_failed=failed,
        raw_rows_inserted=raw_rows_inserted,
        results=results,
    )


@router.get("/ingestion-jobs/{ingestion_job_id}", response_model=IngestionJobResponse)
def get_ingestion_job(
    db: DbSession,
    ingestion_job_id: UUID,
) -> IngestionJobResponse:
    job = db.get(IngestionJob, ingestion_job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job was not found.")
    return IngestionJobResponse.model_validate(job)


@router.get(
    "/batches/{upload_batch_id}/raw-rows/preview",
    response_model=RawRowsPreviewResponse,
)
def preview_raw_rows(
    db: DbSession,
    upload_batch_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 5,
) -> RawRowsPreviewResponse:
    _get_batch_or_404(db, upload_batch_id)
    rows = db.scalars(
        select(TicketRawRow)
        .where(TicketRawRow.upload_batch_id == upload_batch_id)
        .order_by(TicketRawRow.uploaded_file_id.asc(), TicketRawRow.row_number.asc())
        .limit(limit)
    ).all()
    return RawRowsPreviewResponse(
        upload_batch_id=upload_batch_id,
        limit=limit,
        rows=[RawRowPreviewItem.model_validate(row) for row in rows],
        message=None if rows else "No raw rows found. Ingest files first.",
    )


@router.get(
    "/batches/{upload_batch_id}/validation-summary",
    response_model=ValidationSummaryResponse,
)
def get_validation_summary(
    db: DbSession,
    upload_batch_id: UUID,
) -> ValidationSummaryResponse:
    try:
        summary = build_validation_summary(db, upload_batch_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ValidationSummaryResponse(
        upload_batch_id=summary.upload_batch_id,
        total_raw_rows=summary.total_raw_rows,
        missing_ticket_id_count=summary.missing_ticket_id_count,
        missing_created_date_count=summary.missing_created_date_count,
        duplicate_ticket_id_count=summary.duplicate_ticket_id_count,
        duplicate_ticket_ids=summary.duplicate_ticket_ids,
        exact_duplicate_row_count=summary.exact_duplicate_row_count,
        detected_source_columns=summary.detected_source_columns,
        rows_by_uploaded_file=[
            RowsByUploadedFileResponse(
                uploaded_file_id=item.uploaded_file_id,
                original_filename=item.original_filename,
                saved_filename=item.saved_filename,
                row_count=item.row_count,
            )
            for item in summary.rows_by_uploaded_file
        ],
        message=summary.message,
    )


@router.get("/files/{uploaded_file_id}/sheets", response_model=XlsxSheetsResponse)
def get_xlsx_sheets(db: DbSession, uploaded_file_id: UUID) -> XlsxSheetsResponse:
    """Return the worksheet names of an uploaded .xlsx file."""
    uploaded_file = db.get(UploadedFile, uploaded_file_id)
    if uploaded_file is None:
        raise HTTPException(status_code=404, detail="Uploaded file was not found.")
    file_path = Path(uploaded_file.storage_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Stored file was not found on disk.")
    if file_path.suffix.lower() != ".xlsx":
        raise HTTPException(status_code=422, detail="Sheet listing is only available for .xlsx files.")
    try:
        sheets = list_xlsx_sheets(file_path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not read workbook: {exc}") from exc
    return XlsxSheetsResponse(
        uploaded_file_id=uploaded_file_id,
        original_filename=uploaded_file.original_filename,
        sheets=sheets,
    )


@router.post("/files/{uploaded_file_id}/reingest", response_model=IngestionJobResponse)
def reingest_file(
    db: DbSession,
    uploaded_file_id: UUID,
    body: ReingestFileRequest,
) -> IngestionJobResponse:
    """Re-ingest an uploaded file, optionally selecting a specific worksheet."""
    uploaded_file = db.get(UploadedFile, uploaded_file_id)
    if uploaded_file is None:
        raise HTTPException(status_code=404, detail="Uploaded file was not found.")

    if body.sheet_name is not None:
        uploaded_file.sheet_name = body.sheet_name.strip() or None
        db.flush()

    try:
        job = ingest_uploaded_file(db, uploaded_file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IngestionJobAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return IngestionJobResponse.model_validate(job)


@router.get(
    "/batches/{upload_batch_id}/integrity-report",
    response_model=IntegrityReportResponse,
)
def get_integrity_report(
    db: DbSession,
    upload_batch_id: UUID,
) -> IntegrityReportResponse:
    try:
        report = build_integrity_report(db, upload_batch_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return IntegrityReportResponse.model_validate(
        {
            "upload_batch_id": report.upload_batch_id,
            "overall_status": report.overall_status,
            "checks": [check.__dict__ for check in report.checks],
        }
    )


@router.get("/batches/{upload_batch_id}/workflow-status")
def get_batch_workflow_status(
    db: DbSession,
    upload_batch_id: UUID,
) -> dict:
    """Return the workflow completion status for each step of a batch."""
    batch = _get_batch_or_404(db, upload_batch_id)
    ticket_type = batch.ticket_type

    # Step 1: Upload — always done (batch exists)
    upload_done = True

    # Step 2: Ingest — raw rows exist
    raw_count = db.scalar(
        select(func.count(TicketRawRow.id)).where(
            TicketRawRow.upload_batch_id == upload_batch_id
        )
    ) or 0
    ingest_done = raw_count > 0

    # Step 3: Map Columns — column_mappings rows exist with source_col set
    mapped_count = db.scalar(
        select(func.count(ColumnMapping.id)).where(
            ColumnMapping.ticket_type == ticket_type,
            ColumnMapping.source_col.is_not(None),
        )
    ) or 0
    total_target = db.scalar(
        select(func.count(ColumnMapping.id)).where(
            ColumnMapping.ticket_type == ticket_type,
        )
    ) or 0
    map_done = mapped_count > 0

    # Step 4: Copy to Target — tickets exist for this batch
    tickets_count = db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.upload_batch_id == upload_batch_id
        )
    ) or 0
    copy_done = tickets_count > 0

    # Step 5: Apply Scope — tickets from this batch have is_in_scope set (not False from default)
    # We consider it done if any ticket is in-scope (scope has been explicitly applied)
    in_scope_count = db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.upload_batch_id == upload_batch_id,
            Ticket.is_in_scope.is_(True),
        )
    ) or 0
    out_scope_explicit = db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.upload_batch_id == upload_batch_id,
            Ticket.out_of_scope_reason.is_not(None),
        )
    ) or 0
    scope_done = copy_done and (in_scope_count > 0 or out_scope_explicit > 0)

    # Step 6: Enrich — tickets from this batch have application_inventory_id set
    enriched_count = db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.upload_batch_id == upload_batch_id,
            Ticket.application_inventory_id.is_not(None),
        )
    ) or 0
    enrich_done = enriched_count > 0

    return {
        "batch_id": str(upload_batch_id),
        "batch_name": batch.batch_name,
        "ticket_type": ticket_type,
        "steps": {
            "upload":         {"done": upload_done,  "detail": "1 batch"},
            "ingest":         {"done": ingest_done,  "detail": f"{raw_count:,} raw rows"},
            "map_columns":    {"done": map_done,      "detail": f"{mapped_count}/{total_target or '?'} columns mapped" if total_target else f"{mapped_count} mapped"},
            "copy_to_target": {"done": copy_done,    "detail": f"{tickets_count:,} tickets"},
            "apply_scope":    {"done": scope_done,   "detail": f"{in_scope_count:,} in-scope"},
            "enrich":         {"done": enrich_done,  "detail": f"{enriched_count:,} enriched"},
        },
    }
