from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Project
from app.schemas.normalization import (
    ApplyScopeRequest,
    ApplyScopeResponse,
    ClearTicketsRequest,
    ClearTicketsResponse,
    NormalizeRequest,
    NormalizeResponse,
    NormalizeTypeResult,
)
from app.services.normalization import apply_scope_flags, clear_tickets_by_type, normalize_project

router = APIRouter(prefix="/normalization", tags=["normalization"])
DbSession = Annotated[Session, Depends(get_db)]

ALLOWED_TICKET_TYPES = {"INCIDENT", "SERVICE_CATALOG_TASK", "PROBLEM", "CHANGE"}


@router.post("/run", response_model=NormalizeResponse)
def run_normalization(request: NormalizeRequest, db: DbSession) -> NormalizeResponse:
    project = db.get(Project, request.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    ticket_types = [t.strip().upper() for t in request.ticket_types]
    invalid = [t for t in ticket_types if t not in ALLOWED_TICKET_TYPES]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported ticket_type(s): {', '.join(invalid)}.",
        )

    results, scope_counts = normalize_project(db, request.project_id, ticket_types)
    return NormalizeResponse(
        project_id=request.project_id,
        results=[
            NormalizeTypeResult(
                ticket_type=result.ticket_type,
                raw_rows=result.raw_rows,
                normalized=result.normalized,
                skipped_no_ticket_number=result.skipped_no_ticket_number,
            )
            for result in results
        ],
        in_scope=scope_counts["in_scope"],
        out_of_scope=scope_counts["out_of_scope"],
    )


@router.post("/apply-scope", response_model=ApplyScopeResponse)
def apply_scope(request: ApplyScopeRequest, db: DbSession) -> ApplyScopeResponse:
    project = db.get(Project, request.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")
    counts = apply_scope_flags(db, request.project_id)
    return ApplyScopeResponse(
        project_id=request.project_id,
        in_scope=counts["in_scope"],
        out_of_scope=counts["out_of_scope"],
    )


@router.delete("/tickets", response_model=ClearTicketsResponse)
def delete_tickets_by_type(request: ClearTicketsRequest, db: DbSession) -> ClearTicketsResponse:
    """Delete all normalized tickets of a given type for the project.

    Use when you need to re-upload a replacement file and want a clean slate:
    1. Delete the old batch from the Batches panel (marks it deleted — normalization skips it).
    2. Call this endpoint to remove the stale normalized tickets.
    3. Upload the replacement file, ingest it, then re-normalize.
    """
    project = db.get(Project, request.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")
    ticket_type = request.ticket_type.strip().upper()
    if ticket_type not in ALLOWED_TICKET_TYPES:
        raise HTTPException(status_code=422, detail=f"Unsupported ticket_type: {ticket_type}.")
    count = clear_tickets_by_type(db, request.project_id, ticket_type)
    return ClearTicketsResponse(
        project_id=request.project_id,
        ticket_type=ticket_type,
        tickets_deleted=count,
    )
