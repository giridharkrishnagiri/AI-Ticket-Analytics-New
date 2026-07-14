"""Data-integrity checks for an ingested upload batch.

Each check is expressed as SQL (via text()) so the same logic can be run by hand
from psql using backend/sql/mvp2_integrity_checks.sql.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import UploadBatch


@dataclass(frozen=True)
class IntegrityCheck:
    key: str
    label: str
    status: str  # "pass" | "warn" | "fail"
    value: int
    detail: str


@dataclass(frozen=True)
class IntegrityReport:
    upload_batch_id: UUID
    overall_status: str
    checks: list[IntegrityCheck]


def _scalar_int(db: Session, sql: str, batch_id: UUID) -> int:
    return int(db.scalar(text(sql), {"batch_id": str(batch_id)}) or 0)


def build_integrity_report(db: Session, upload_batch_id: UUID) -> IntegrityReport:
    upload_batch = db.get(UploadBatch, upload_batch_id)
    if upload_batch is None:
        raise FileNotFoundError(f"Upload batch {upload_batch_id} was not found.")

    total_files = _scalar_int(
        db,
        "SELECT count(*) FROM uploaded_files WHERE upload_batch_id = :batch_id",
        upload_batch_id,
    )
    ingested_files = _scalar_int(
        db,
        "SELECT count(*) FROM uploaded_files "
        "WHERE upload_batch_id = :batch_id AND status = 'INGESTED'",
        upload_batch_id,
    )
    failed_files = _scalar_int(
        db,
        "SELECT count(*) FROM uploaded_files "
        "WHERE upload_batch_id = :batch_id AND status = 'FAILED'",
        upload_batch_id,
    )
    failed_jobs = _scalar_int(
        db,
        "SELECT count(*) FROM ingestion_jobs "
        "WHERE upload_batch_id = :batch_id AND status = 'FAILED'",
        upload_batch_id,
    )
    total_raw_rows = _scalar_int(
        db,
        "SELECT count(*) FROM ticket_raw_rows WHERE upload_batch_id = :batch_id",
        upload_batch_id,
    )
    missing_ticket_ids = _scalar_int(
        db,
        "SELECT count(*) FROM ticket_raw_rows "
        "WHERE upload_batch_id = :batch_id "
        "AND (raw_ticket_number IS NULL OR btrim(raw_ticket_number) = '')",
        upload_batch_id,
    )
    duplicate_ticket_ids = _scalar_int(
        db,
        "SELECT count(*) FROM ("
        "  SELECT raw_ticket_number FROM ticket_raw_rows "
        "  WHERE upload_batch_id = :batch_id "
        "  AND raw_ticket_number IS NOT NULL AND raw_ticket_number <> '' "
        "  GROUP BY raw_ticket_number HAVING count(*) > 1"
        ") d",
        upload_batch_id,
    )
    exact_duplicate_rows = _scalar_int(
        db,
        "SELECT count(*) FROM ("
        "  SELECT row_hash FROM ticket_raw_rows "
        "  WHERE upload_batch_id = :batch_id "
        "  GROUP BY row_hash HAVING count(*) > 1"
        ") d",
        upload_batch_id,
    )

    checks: list[IntegrityCheck] = []

    checks.append(
        IntegrityCheck(
            key="all_files_ingested",
            label="All uploaded files ingested",
            status="pass" if total_files > 0 and ingested_files == total_files else "fail"
            if total_files > 0
            else "warn",
            value=ingested_files,
            detail=f"{ingested_files} of {total_files} uploaded files have status INGESTED.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="no_failed_files",
            label="No failed files",
            status="fail" if failed_files > 0 else "pass",
            value=failed_files,
            detail=f"{failed_files} uploaded file(s) are in FAILED status.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="no_failed_jobs",
            label="No failed ingestion jobs",
            status="fail" if failed_jobs > 0 else "pass",
            value=failed_jobs,
            detail=f"{failed_jobs} ingestion job(s) failed.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="raw_rows_present",
            label="Raw rows present",
            status="pass" if total_raw_rows > 0 else "fail",
            value=total_raw_rows,
            detail=f"{total_raw_rows} raw rows ingested for this batch.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="missing_ticket_ids",
            label="Rows with a detectable ticket ID",
            status="warn" if missing_ticket_ids > 0 else "pass",
            value=missing_ticket_ids,
            detail=f"{missing_ticket_ids} raw row(s) have no detectable ticket number.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="duplicate_ticket_ids",
            label="Duplicate ticket numbers",
            status="warn" if duplicate_ticket_ids > 0 else "pass",
            value=duplicate_ticket_ids,
            detail=f"{duplicate_ticket_ids} ticket number(s) appear on more than one raw row.",
        )
    )
    checks.append(
        IntegrityCheck(
            key="exact_duplicate_rows",
            label="Exact duplicate rows",
            status="warn" if exact_duplicate_rows > 0 else "pass",
            value=exact_duplicate_rows,
            detail=f"{exact_duplicate_rows} distinct row signature(s) occur more than once.",
        )
    )

    if any(check.status == "fail" for check in checks):
        overall = "fail"
    elif any(check.status == "warn" for check in checks):
        overall = "warn"
    else:
        overall = "pass"

    return IntegrityReport(
        upload_batch_id=upload_batch_id,
        overall_status=overall,
        checks=checks,
    )
