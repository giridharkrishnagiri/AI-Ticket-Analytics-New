from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.column_mapping import (
    auto_suggest,
    get_mapping,
    get_source_columns,
    get_target_columns,
    save_mapping,
    seed_defaults,
)
from app.services.normalization import CopyBatchResult, copy_batch_to_target

router = APIRouter(prefix="/mappings", tags=["mappings"])
DbSession = Annotated[Session, Depends(get_db)]


# ── Request / Response schemas ─────────────────────────────────────────────────

class MappingRow(BaseModel):
    target_col: str
    source_col: str | None = None


class SaveMappingRequest(BaseModel):
    ticket_type: str
    rows: list[MappingRow]


class CopyBatchRequest(BaseModel):
    project_id: UUID
    batch_id: UUID


class CopyBatchResponse(BaseModel):
    batch_id: UUID
    ticket_type: str
    raw_rows: int
    tickets_copied: int
    skipped_no_ticket_number: int


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("/target-columns")
def list_target_columns() -> list[dict]:
    """Return all mappable target columns with metadata."""
    return get_target_columns()


@router.get("")
def get_saved_mapping(
    db: DbSession,
    ticket_type: Annotated[str, Query()],
) -> list[dict]:
    """Return the current saved mapping for a ticket type.

    Each item has: target_col, label, required, section, order, source_col.
    source_col is null for unmapped columns.
    """
    return get_mapping(db, ticket_type.upper())


@router.get("/source-columns")
def list_source_columns(
    db: DbSession,
    batch_id: Annotated[UUID, Query()],
) -> list[str]:
    """Return all unique column names found in raw rows for a batch."""
    cols = get_source_columns(db, batch_id)
    if not cols:
        raise HTTPException(
            status_code=404,
            detail="No raw rows found for this batch. Ingest files first.",
        )
    return cols


@router.get("/suggest")
def suggest_mapping(
    db: DbSession,
    ticket_type: Annotated[str, Query()],
    batch_id: Annotated[UUID, Query()],
) -> list[dict]:
    """Auto-suggest source→target mapping using seed defaults + fuzzy matching.

    Returns the same shape as /mappings/saved but with auto-suggested source_col.
    The user can accept, override, or clear each suggestion before saving.
    """
    source_cols = get_source_columns(db, batch_id)
    return auto_suggest(ticket_type.upper(), source_cols)


@router.put("")
def update_mapping(
    db: DbSession,
    body: SaveMappingRequest,
) -> dict:
    """Save the column mapping for a ticket type.

    Upserts all rows. Pass source_col=null to clear a mapping.
    """
    count = save_mapping(
        db,
        body.ticket_type,
        [r.model_dump() for r in body.rows],
    )
    return {"ticket_type": body.ticket_type.upper(), "rows_saved": count}


@router.post("/seed-defaults")
def seed_default_mappings(db: DbSession) -> dict:
    """Populate column_mappings with built-in defaults for INCIDENT and SC_TASK.

    Safe to call multiple times — skips if any rows already exist.
    """
    return seed_defaults(db)


@router.post("/copy-batch", response_model=CopyBatchResponse)
def copy_batch(
    db: DbSession,
    body: CopyBatchRequest,
) -> CopyBatchResponse:
    """Copy raw rows from a specific batch into the tickets table.

    Uses the column mapping saved for that batch's ticket type.
    Sets upload_batch_id on every inserted/updated ticket.
    Does NOT apply scope flags — call POST /normalization/apply-scope separately.
    """
    try:
        result: CopyBatchResult = copy_batch_to_target(db, body.project_id, body.batch_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CopyBatchResponse(
        batch_id=result.batch_id,
        ticket_type=result.ticket_type,
        raw_rows=result.raw_rows,
        tickets_copied=result.tickets_copied,
        skipped_no_ticket_number=result.skipped_no_ticket_number,
    )
