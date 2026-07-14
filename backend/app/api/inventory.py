from __future__ import annotations

import hashlib
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Project
from app.services.cmdb_inventory import (
    CiLoadResult,
    EnrichResult,
    ScopeLoadResult,
    enrich_tickets_from_cmdb,
    generate_scope_template_xlsx,
    get_inventory_summary,
    iter_cmdb_rows,
    load_application_inventory,
    load_assignment_group_scope,
    parse_scope_file_rows,
)
from app.services.storage import storage_service
from app.services.upload_storage import UPLOAD_CHUNK_SIZE, sanitize_filename

router = APIRouter(prefix="/inventory", tags=["inventory"])
DbSession = Annotated[Session, Depends(get_db)]

CMDB_SUBDIR = "cmdb"
SCOPE_SUBDIR = "scope"


# ── response schemas ──────────────────────────────────────────────────────────

class CiLoadResponse(BaseModel):
    project_id: UUID
    source_filename: str
    sheet_name: str | None
    ci_rows_loaded: int
    ci_rows_skipped_blank: int


class ScopeLoadResponse(BaseModel):
    project_id: UUID
    source_filename: str
    groups_loaded: int
    groups_in_scope: int
    groups_out_of_scope: int
    groups_skipped_blank: int


class EnrichResponse(BaseModel):
    project_id: UUID
    tickets_enriched: int
    tickets_in_scope: int
    tickets_out_of_scope: int
    total_tickets: int


class InventorySummaryResponse(BaseModel):
    project_id: UUID
    total_ci: int
    total_groups: int
    in_scope_groups: int
    out_of_scope_groups: int
    tickets_enriched: int
    tickets_in_scope: int
    tickets_out_of_scope: int
    total_tickets: int


# ── file storage helper ───────────────────────────────────────────────────────

async def _save_to_subdir(subdir: str, file: UploadFile) -> "Path":
    from pathlib import Path

    dest_dir = storage_service.uploads_dir / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(file.filename)
    stored_path = dest_dir / f"{uuid4().hex}_{safe_name}"

    checksum = hashlib.sha256()
    try:
        with stored_path.open("wb") as dest:
            while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                checksum.update(chunk)
                dest.write(chunk)
    except OSError as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Failed to save file: {exc}") from exc
    finally:
        await file.close()

    return stored_path


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.post("/upload", response_model=CiLoadResponse)
async def upload_cmdb(
    db: DbSession,
    project_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    sheet_name: Annotated[str | None, Form()] = None,
) -> CiLoadResponse:
    """Upload CMDB / Application Inventory xlsx.

    Reloads application_inventory_items only.
    Does NOT modify assignment_group_scope, scope flags, or tickets.
    Use POST /inventory/enrich separately after reviewing the loaded CIs.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="Only .xlsx files are accepted for CMDB upload.")

    stored_path = await _save_to_subdir(CMDB_SUBDIR, file)

    try:
        chosen_sheet = (sheet_name or "").strip() or None
        cmdb_rows = iter_cmdb_rows(stored_path, sheet_name=chosen_sheet)
        if not cmdb_rows:
            raise HTTPException(status_code=422, detail="No data rows found in the CMDB file.")

        result: CiLoadResult = load_application_inventory(
            db=db,
            project_id=project_id,
            cmdb_rows=cmdb_rows,
            source_filename=file.filename or stored_path.name,
            sheet_name=chosen_sheet,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"CMDB processing failed: {exc}") from exc

    return CiLoadResponse(
        project_id=project_id,
        source_filename=result.source_filename,
        sheet_name=result.sheet_name,
        ci_rows_loaded=result.ci_rows_loaded,
        ci_rows_skipped_blank=result.ci_rows_skipped_blank,
    )


@router.post("/upload-scope", response_model=ScopeLoadResponse)
async def upload_assignment_group_scope(
    db: DbSession,
    project_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
) -> ScopeLoadResponse:
    """Upload Assignment Group Scope file (xlsx or csv).

    Expected columns (case-insensitive):
      Assignment Group | Functional Track | In Scope (Yes / No)

    Upserts assignment_group_scope rows only.
    Does NOT apply scope flags to tickets — use POST /normalization/apply-scope for that.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")
    if not file.filename or not file.filename.lower().split(".")[-1] in {"xlsx", "csv"}:
        raise HTTPException(status_code=422, detail="Only .xlsx or .csv files are accepted.")

    stored_path = await _save_to_subdir(SCOPE_SUBDIR, file)

    try:
        scope_rows = parse_scope_file_rows(stored_path)
        if not scope_rows:
            raise HTTPException(status_code=422, detail="No data rows found in the scope file.")

        result: ScopeLoadResult = load_assignment_group_scope(
            db=db,
            project_id=project_id,
            client_id=project.client_id,
            scope_rows=scope_rows,
            source_filename=file.filename or stored_path.name,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Scope file processing failed: {exc}") from exc

    return ScopeLoadResponse(
        project_id=project_id,
        source_filename=result.source_filename,
        groups_loaded=result.groups_loaded,
        groups_in_scope=result.groups_in_scope,
        groups_out_of_scope=result.groups_out_of_scope,
        groups_skipped_blank=result.groups_skipped_blank,
    )


@router.post("/enrich", response_model=EnrichResponse)
def enrich_tickets(
    db: DbSession,
    project_id: Annotated[UUID, Query()],
) -> EnrichResponse:
    """Manually trigger CMDB enrichment of tickets.

    For each ticket whose business_service matches a loaded CI name,
    copies functional_track, parent_application_name, support_lead,
    ams_owner, supported_by_vendor, service_type, sap_non_sap, etc.
    onto the ticket row.

    Run this after uploading the CMDB file and reviewing the CI count.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    result: EnrichResult = enrich_tickets_from_cmdb(db, project_id)
    return EnrichResponse(
        project_id=project_id,
        tickets_enriched=result.tickets_enriched,
        tickets_in_scope=result.tickets_in_scope,
        tickets_out_of_scope=result.tickets_out_of_scope,
        total_tickets=result.total_tickets,
    )


@router.get("/summary", response_model=InventorySummaryResponse)
def get_summary(
    db: DbSession,
    project_id: Annotated[UUID, Query()],
) -> InventorySummaryResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")
    data = get_inventory_summary(db, project_id)
    return InventorySummaryResponse(project_id=project_id, **data)


@router.get("/scope-template")
def download_scope_template() -> Response:
    """Download the Assignment Group Scope xlsx template."""
    xlsx_bytes = generate_scope_template_xlsx()
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="assignment_group_scope_template.xlsx"'},
    )
