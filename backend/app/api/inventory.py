from __future__ import annotations

import hashlib
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Project
from app.services.cmdb_inventory import (
    CmdbLoadResult,
    get_inventory_summary,
    iter_cmdb_rows,
    load_cmdb_into_db,
)
from app.services.storage import storage_service
from app.services.upload_storage import UPLOAD_CHUNK_SIZE, sanitize_filename

router = APIRouter(prefix="/inventory", tags=["inventory"])
DbSession = Annotated[Session, Depends(get_db)]


class CmdbLoadResponse(BaseModel):
    project_id: UUID
    source_filename: str
    sheet_name: str | None
    ci_rows_loaded: int
    ci_rows_skipped_blank: int
    groups_loaded: int
    groups_in_scope: int
    groups_out_of_scope: int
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


@router.post("/upload", response_model=CmdbLoadResponse)
async def upload_cmdb(
    db: DbSession,
    project_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    sheet_name: Annotated[str | None, Form()] = None,
) -> CmdbLoadResponse:
    """Upload the CMDB / Application Inventory xlsx and trigger a full reload.

    The file must be the two-row-header xlsx format:
      Row 0 → column numbers (skipped)
      Row 1 → actual column names
      Row 2+ → data

    Steps performed automatically after parsing:
      1. Reload application_inventory_items (wipe + insert).
      2. Upsert assignment_group_scope from unique Support group values.
      3. Re-apply scope flags on all tickets.
      4. Enrich tickets with denormalized CI fields.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project was not found.")

    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=422, detail="Only .xlsx files are accepted for CMDB upload."
        )

    # Store file in uploads/cmdb/<uuid>_<name>.xlsx
    cmdb_dir = storage_service.uploads_dir / "cmdb"
    cmdb_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(file.filename)
    stored_path = cmdb_dir / f"{uuid4().hex}_{safe_name}"

    checksum = hashlib.sha256()
    try:
        with stored_path.open("wb") as dest:
            while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                checksum.update(chunk)
                dest.write(chunk)
    except OSError as exc:
        stored_path.unlink(missing_ok=True)
        await file.close()
        raise HTTPException(status_code=500, detail=f"Failed to save file: {exc}") from exc
    finally:
        await file.close()

    try:
        chosen_sheet = (sheet_name or "").strip() or None
        cmdb_rows = iter_cmdb_rows(stored_path, sheet_name=chosen_sheet)
        if not cmdb_rows:
            raise HTTPException(
                status_code=422, detail="No data rows found in the CMDB file."
            )

        result: CmdbLoadResult = load_cmdb_into_db(
            db=db,
            project_id=project_id,
            client_id=project.client_id,
            cmdb_rows=cmdb_rows,
            source_filename=file.filename,
            sheet_name=chosen_sheet,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"CMDB processing failed: {exc}"
        ) from exc

    return CmdbLoadResponse(
        project_id=project_id,
        source_filename=file.filename,
        sheet_name=chosen_sheet,
        ci_rows_loaded=result.ci_rows_loaded,
        ci_rows_skipped_blank=result.ci_rows_skipped_blank,
        groups_loaded=result.groups_loaded,
        groups_in_scope=result.groups_in_scope,
        groups_out_of_scope=result.groups_out_of_scope,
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
