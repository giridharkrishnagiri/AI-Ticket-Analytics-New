"""V3 normalization: stream raw rows -> single tickets table (bounded memory).

- Builds plain dicts from raw rows using the field mapping.
- Upserts in bounded chunks via INSERT ... ON CONFLICT (project_id, ticket_number)
  DO UPDATE, so the database handles cross-file dedup ("latest row wins") without
  holding the whole dataset in memory.
- Scope is applied as one set-based UPDATE joining tickets to assignment_group_scope.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Ticket, TicketRawRow
from app.models.upload_batch import UploadBatch
from app.services.mapping import convert_field, default_mapping_for
from app.services.column_mapping import get_mapping_dict

_BATCH_STATUS_DELETED = "deleted"

NORMALIZE_READ_BATCH_SIZE = 2_000
_TICKET_COLUMNS = {c.name for c in Ticket.__table__.columns}
_UPSERT_SKIP = {"id", "project_id", "ticket_number", "ingested_at"}

# SQL expression mirroring mapping.normalize_match_key (collapse spaces, trim, casefold).
_AG_KEY_SQL = "lower(btrim(regexp_replace({col}, '\\s+', ' ', 'g')))"


@dataclass
class NormalizeResult:
    ticket_type: str
    raw_rows: int
    normalized: int
    skipped_no_ticket_number: int


def build_ticket_values(
    raw_row: TicketRawRow,
    mapping: Mapping[str, str],
    project_id: UUID,
) -> dict | None:
    raw = raw_row.raw_data
    values: dict = {
        "id": uuid4(),
        "project_id": project_id,
        "upload_batch_id": raw_row.upload_batch_id,
        "uploaded_file_id": raw_row.uploaded_file_id,
        "raw_row_id": raw_row.id,
        "ticket_type": raw_row.ticket_type,
        "is_in_scope": False,
        "is_batch_related": False,
    }
    for field, source_column in mapping.items():
        if field in _TICKET_COLUMNS:
            values[field] = convert_field(field, raw.get(source_column))

    ticket_number = values.get("ticket_number")
    if not ticket_number:
        return None

    created_at = values.get("created_at")
    values["month_key"] = created_at.strftime("%Y-%m") if created_at else None
    return values


def _upsert_chunk(db: Session, rows: list[dict]) -> None:
    if not rows:
        return
    # Dedup within the chunk (ON CONFLICT cannot touch the same row twice in one
    # statement); keep the last occurrence in file order.
    deduped: dict[str, dict] = {}
    for row in rows:
        deduped[row["ticket_number"]] = row
    payload = list(deduped.values())

    stmt = pg_insert(Ticket)
    update_columns = {
        key: stmt.excluded[key]
        for key in payload[0]
        if key not in _UPSERT_SKIP
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=["project_id", "ticket_number"],
        set_=update_columns,
    )
    db.execute(stmt, payload)


def normalize_ticket_type(db: Session, project_id: UUID, ticket_type: str) -> NormalizeResult:
    mapping = default_mapping_for(ticket_type)
    if not mapping:
        return NormalizeResult(ticket_type, 0, 0, 0)

    chunk_size = max(1, get_settings().ams_processing_bulk_chunk_size)
    statement = (
        select(TicketRawRow)
        .join(UploadBatch, TicketRawRow.upload_batch_id == UploadBatch.id)
        .where(
            TicketRawRow.project_id == project_id,
            TicketRawRow.ticket_type == ticket_type,
            UploadBatch.status != _BATCH_STATUS_DELETED,
        )
        .order_by(TicketRawRow.uploaded_file_id.asc(), TicketRawRow.row_number.asc())
    )

    raw_rows = 0
    normalized = 0
    skipped = 0
    pending: list[dict] = []

    for raw_row in db.scalars(statement).yield_per(NORMALIZE_READ_BATCH_SIZE):
        raw_rows += 1
        values = build_ticket_values(raw_row, mapping, project_id)
        if values is None:
            skipped += 1
            continue
        pending.append(values)
        normalized += 1
        if len(pending) >= chunk_size:
            _upsert_chunk(db, pending)
            db.commit()
            pending.clear()

    if pending:
        _upsert_chunk(db, pending)
        db.commit()

    return NormalizeResult(
        ticket_type=ticket_type,
        raw_rows=raw_rows,
        normalized=normalized,
        skipped_no_ticket_number=skipped,
    )


def apply_scope_flags(db: Session, project_id: UUID) -> dict[str, int]:
    """Set tickets.is_in_scope from assignment_group_scope (one set-based pass).

    Reused by normalization and by the Maintenance scope editor. Order:
    default everything out-of-scope, mark blanks, then apply group scope.
    """
    params = {"p": str(project_id)}
    ag_key = _AG_KEY_SQL.format(col="t.assignment_group")

    db.execute(
        text(
            "UPDATE tickets SET is_in_scope = false, "
            "out_of_scope_reason = 'assignment_group_not_in_scope_reference' "
            "WHERE project_id = :p"
        ),
        params,
    )
    db.execute(
        text(
            "UPDATE tickets SET is_in_scope = false, "
            "out_of_scope_reason = 'blank_assignment_group' "
            "WHERE project_id = :p "
            "AND (assignment_group IS NULL OR btrim(assignment_group) = '')"
        ),
        params,
    )
    db.execute(
        text(
            "UPDATE tickets t SET is_in_scope = s.is_in_scope, "
            "out_of_scope_reason = CASE WHEN s.is_in_scope THEN NULL "
            "ELSE 'assignment_group_out_of_scope' END "
            "FROM assignment_group_scope s "
            "WHERE t.project_id = :p AND s.project_id = :p "
            f"AND s.assignment_group_key = {ag_key}"
        ),
        params,
    )
    db.commit()

    in_scope = int(
        db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.project_id == project_id, Ticket.is_in_scope.is_(True)
            )
        )
        or 0
    )
    out_scope = int(
        db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.project_id == project_id, Ticket.is_in_scope.is_(False)
            )
        )
        or 0
    )
    return {"in_scope": in_scope, "out_of_scope": out_scope}


def normalize_project(
    db: Session,
    project_id: UUID,
    ticket_types: list[str],
) -> tuple[list[NormalizeResult], dict[str, int]]:
    results = [normalize_ticket_type(db, project_id, tt) for tt in ticket_types]
    scope_counts = apply_scope_flags(db, project_id)
    return results, scope_counts


@dataclass
class CopyBatchResult:
    batch_id: UUID
    ticket_type: str
    raw_rows: int
    tickets_copied: int
    skipped_no_ticket_number: int


def copy_batch_to_target(db: Session, project_id: UUID, batch_id: UUID) -> CopyBatchResult:
    """Copy raw rows from one specific batch into the tickets table.

    Uses the column mapping from the column_mappings DB table (falls back to
    built-in mapping.py seeds for INCIDENT and SC_TASK).
    Sets upload_batch_id on every inserted/updated ticket.
    Does NOT apply scope flags — call apply_scope_flags separately.
    """
    batch = db.get(UploadBatch, batch_id)
    if batch is None:
        raise ValueError(f"Batch {batch_id} not found")
    if batch.status == _BATCH_STATUS_DELETED:
        raise ValueError(f"Batch {batch_id} has been deleted")

    ticket_type = batch.ticket_type
    mapping = get_mapping_dict(db, ticket_type)
    if not mapping:
        raise ValueError(
            f"No column mapping found for ticket type '{ticket_type}'. "
            "Configure the mapping before copying to target."
        )

    chunk_size = max(1, get_settings().ams_processing_bulk_chunk_size)
    statement = (
        select(TicketRawRow)
        .where(
            TicketRawRow.project_id == project_id,
            TicketRawRow.upload_batch_id == batch_id,
        )
        .order_by(TicketRawRow.row_number.asc())
    )

    raw_rows = 0
    tickets_copied = 0
    skipped = 0
    pending: list[dict] = []

    for raw_row in db.scalars(statement).yield_per(NORMALIZE_READ_BATCH_SIZE):
        raw_rows += 1
        values = build_ticket_values(raw_row, mapping, project_id)
        if values is None:
            skipped += 1
            continue
        pending.append(values)
        tickets_copied += 1
        if len(pending) >= chunk_size:
            _upsert_chunk(db, pending)
            db.commit()
            pending.clear()

    if pending:
        _upsert_chunk(db, pending)
        db.commit()

    return CopyBatchResult(
        batch_id=batch_id,
        ticket_type=ticket_type,
        raw_rows=raw_rows,
        tickets_copied=tickets_copied,
        skipped_no_ticket_number=skipped,
    )


def clear_tickets_by_type(db: Session, project_id: UUID, ticket_type: str) -> int:
    """Delete all normalized tickets of the given type for the project.

    Use before re-normalizing after uploading a replacement file, so orphan
    tickets from the old file are removed rather than left behind.
    """
    result = db.execute(
        delete(Ticket).where(
            Ticket.project_id == project_id,
            Ticket.ticket_type == ticket_type,
        )
    )
    db.commit()
    return result.rowcount if result.rowcount != -1 else 0
