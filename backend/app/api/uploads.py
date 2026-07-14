from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import IngestionJob, Project, TicketRawRow, UploadBatch, UploadedFile
from app.schemas.upload import (
    BatchIngestResponse,
    IngestionJobResponse,
    IntegrityReportResponse,
    RawRowPreviewItem,
    RawRowsPreviewResponse,
    RowsByUploadedFileResponse,
    UploadBatchResponse,
    UploadCreateResponse,
    UploadedFileResponse,
    ValidationSummaryResponse,
)
from app.services.ingestion import (
    IngestionError,
    IngestionJobAlreadyRunningError,
    build_validation_summary,
    ingest_upload_batch,
    ingest_uploaded_file,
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
ALLOWED_PERIOD_TYPES = {"MONTHLY", "SNAPSHOT"}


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


def _normalize_period_type(value: str) -> str:
    normalized = value.strip().upper()
    if normalized not in ALLOWED_PERIOD_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported period_type '{value}'. Use MONTHLY or SNAPSHOT.",
        )
    return normalized


def _validate_month_key(month_key: str | None) -> str:
    if not month_key:
        raise HTTPException(
            status_code=422,
            detail="month_key (YYYY-MM) is required for MONTHLY uploads.",
        )
    text = month_key.strip()
    try:
        year, month = text.split("-")
        if len(year) != 4 or not (1 <= int(month) <= 12):
            raise ValueError
    except (ValueError, AttributeError) as exc:
        raise HTTPException(
            status_code=422,
            detail=f"month_key must be in YYYY-MM format, got '{month_key}'.",
        ) from exc
    return text


def _parse_snapshot_date(snapshot_date: str | None) -> date:
    if not snapshot_date or not snapshot_date.strip():
        return utc_now().date()
    try:
        return date.fromisoformat(snapshot_date.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"snapshot_date must be in YYYY-MM-DD format, got '{snapshot_date}'.",
        ) from exc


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


@router.post("", response_model=UploadCreateResponse)
async def create_upload(
    db: DbSession,
    project_id: Annotated[UUID, Form()],
    ticket_type: Annotated[str, Form()],
    batch_name: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
    period_type: Annotated[str, Form()] = "MONTHLY",
    month_key: Annotated[str | None, Form()] = None,
    snapshot_date: Annotated[str | None, Form()] = None,
    source_system: Annotated[str | None, Form()] = None,
    uploaded_by: Annotated[str | None, Form()] = None,
) -> UploadCreateResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    normalized_ticket_type = _normalize_ticket_type(ticket_type)
    normalized_period_type = _normalize_period_type(period_type)
    batch_name_value = batch_name.strip()
    if not batch_name_value:
        raise HTTPException(status_code=422, detail="batch_name is required.")

    resolved_month_key: str | None = None
    resolved_snapshot_date: date | None = None
    if normalized_period_type == "MONTHLY":
        resolved_month_key = _validate_month_key(month_key)
    else:
        resolved_snapshot_date = _parse_snapshot_date(snapshot_date)

    if not files:
        raise HTTPException(status_code=422, detail="Select at least one file to upload.")
    for upload_file in files:
        if not is_allowed_upload_filename(upload_file.filename):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unsupported file '{upload_file.filename}'. "
                    "Only .csv and .xlsx are allowed."
                ),
            )

    batch = db.scalar(
        select(UploadBatch).where(
            UploadBatch.project_id == project_id,
            UploadBatch.month_key.is_(resolved_month_key)
            if resolved_month_key is None
            else UploadBatch.month_key == resolved_month_key,
            UploadBatch.batch_name == batch_name_value,
        )
    )
    if batch is not None and batch.status in HIDDEN_STATUSES:
        batch = None

    if batch is None:
        batch = UploadBatch(
            project_id=project_id,
            month_key=resolved_month_key,
            period_type=normalized_period_type,
            snapshot_date=resolved_snapshot_date,
            batch_name=batch_name_value,
            source_system=source_system,
            status=BATCH_STATUS_UPLOADED,
            uploaded_by=uploaded_by,
        )
        db.add(batch)
        db.flush()

    saved_files: list[UploadedFile] = []
    for upload_file in files:
        saved = await save_upload_file(batch.id, upload_file)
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
        saved_files.append(uploaded_file)

    batch.file_count = int(
        db.scalar(
            select(func.count(UploadedFile.id)).where(UploadedFile.upload_batch_id == batch.id)
        )
        or 0
    ) + len(saved_files)
    batch.total_size_bytes = (batch.total_size_bytes or 0) + sum(
        f.size_bytes for f in saved_files
    )
    batch.status = BATCH_STATUS_UPLOADED
    db.commit()
    db.refresh(batch)

    return UploadCreateResponse(
        batch=_build_batch_response(db, batch),
        files=[UploadedFileResponse.model_validate(f) for f in saved_files],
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


@router.delete("/batches/{upload_batch_id}", response_model=UploadBatchResponse)
def delete_batch(
    db: DbSession,
    upload_batch_id: UUID,
) -> UploadBatchResponse:
    batch = _get_batch_or_404(db, upload_batch_id)
    batch.status = BATCH_STATUS_DELETED
    batch.deleted_at = utc_now()
    db.commit()
    db.refresh(batch)
    return _build_batch_response(db, batch)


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
