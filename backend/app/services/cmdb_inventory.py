"""CMDB / Application Inventory loading service.

Two separate upload paths:
  1. CMDB xlsx (two-row header) → application_inventory_items only.
     Does NOT touch assignment_group_scope, scope flags, or ticket enrichment.
  2. Assignment Group Scope file (single-header xlsx/csv) →
     assignment_group_scope only.

Manual action functions (called explicitly by the user via the UI):
  - apply_scope_flags (in normalization.py)
  - enrich_tickets_from_cmdb (this module)

CMDB file format (xlsx)
-----------------------
  Row 0  → column numbers (1, 2 … 140) — skipped
  Row 1  → actual column names
  Row 2+ → data

Assignment Group Scope file format (xlsx or csv)
-------------------------------------------------
  Row 0  → header: Assignment Group | Functional Track | In Scope
  Row 1+ → data  (In Scope: "Yes" / "No")
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from openpyxl import Workbook, load_workbook
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import ApplicationInventoryItem, AssignmentGroupScope, Ticket
from app.services.mapping import normalize_match_key

# ── CMDB column map ────────────────────────────────────────────────────────────
_CI_COLUMN_MAP: dict[str, str] = {
    "Business Service CI Name": "business_service_ci_name",
    "Business criticality": "business_critical",
    "Support Lead": "support_lead",
    "AMS Lead": "ams_owner",
    "Functional_Track": "functional_track",
    "Parent Business Application": "parent_application_name",
    "Service Type": "service_type",
    "Service Entitlement": "service_entitlement",
    "Support group": "assignment_group",
    "Supported By Vendor": "supported_by_vendor",
    "Subcategory": "sap_non_sap",
}

# CI fields to denormalize onto tickets (column names must match both models)
_DENORM_FIELDS: tuple[str, ...] = (
    "business_service_ci_name",
    "functional_track",
    "parent_application_name",
    "support_lead",
    "ams_owner",
    "supported_by_vendor",
    "service_type",
    "service_entitlement",
    "sap_non_sap",
    "business_critical",
)

# ── result types ───────────────────────────────────────────────────────────────

@dataclass
class CiLoadResult:
    ci_rows_loaded: int
    ci_rows_skipped_blank: int
    source_filename: str
    sheet_name: str | None


@dataclass
class ScopeLoadResult:
    groups_loaded: int
    groups_in_scope: int
    groups_out_of_scope: int
    groups_skipped_blank: int
    source_filename: str


@dataclass
class EnrichResult:
    tickets_enriched: int
    tickets_in_scope: int
    tickets_out_of_scope: int
    total_tickets: int


# ── helpers ────────────────────────────────────────────────────────────────────

def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def _to_json_safe(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, bool | int | float | str | type(None)):
        return value
    return str(value)


# ── CMDB xlsx reader ──────────────────────────────────────────────────────────

def iter_cmdb_rows(path: Path, sheet_name: str | None = None) -> list[dict[str, Any]]:
    """Parse CMDB xlsx (two-row header: row 0 = col numbers, row 1 = col names)."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name and sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb.worksheets[0]
        all_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if len(all_rows) < 2:
        return []

    raw_headers = all_rows[1]  # row 1 = actual column names
    headers = [
        str(h).strip() if h is not None else f"_col_{i}"
        for i, h in enumerate(raw_headers)
    ]

    result: list[dict[str, Any]] = []
    for row in all_rows[2:]:  # data starts at row 2
        if all(v is None for v in row):
            continue
        result.append({headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))})
    return result


def list_cmdb_sheets(path: Path) -> list[str]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


# ── CMDB CI loader ─────────────────────────────────────────────────────────────

def load_application_inventory(
    db: Session,
    project_id: UUID,
    cmdb_rows: list[dict[str, Any]],
    source_filename: str,
    sheet_name: str | None = None,
) -> CiLoadResult:
    """Wipe and reload application_inventory_items. Does not touch scope or tickets."""
    db.execute(
        delete(ApplicationInventoryItem).where(
            ApplicationInventoryItem.project_id == project_id
        )
    )
    db.flush()

    ci_insert_rows: list[dict[str, Any]] = []
    ci_rows_skipped = 0

    for file_row_num, raw_row in enumerate(cmdb_rows, start=3):
        mapped: dict[str, Any] = {
            field_name: _str_or_none(raw_row.get(cmdb_col))
            for cmdb_col, field_name in _CI_COLUMN_MAP.items()
        }

        ci_name = mapped.get("business_service_ci_name")
        if not ci_name:
            ci_rows_skipped += 1  # tracked but still inserted

        cmdb_payload = {k: _to_json_safe(v) for k, v in raw_row.items()}
        support_group = mapped.get("assignment_group")

        ci_insert_rows.append({
            "id": uuid4(),
            "project_id": project_id,
            "business_service_ci_name": ci_name,
            "business_critical": mapped.get("business_critical"),
            "support_lead": mapped.get("support_lead"),
            "ams_owner": mapped.get("ams_owner"),
            "functional_track": mapped.get("functional_track"),
            "parent_application_name": mapped.get("parent_application_name"),
            "service_type": mapped.get("service_type"),
            "service_entitlement": mapped.get("service_entitlement"),
            "assignment_group": support_group,
            "supported_by_vendor": mapped.get("supported_by_vendor"),
            "sap_non_sap": mapped.get("sap_non_sap"),
            "scope_status": "unknown",
            "is_current": True,
            "source_filename": source_filename,
            "source_sheet_name": sheet_name,
            "source_row_number": file_row_num,
            "cmdb_payload": cmdb_payload,
        })

    if ci_insert_rows:
        db.execute(insert(ApplicationInventoryItem), ci_insert_rows)
    db.commit()

    return CiLoadResult(
        ci_rows_loaded=len(ci_insert_rows),
        ci_rows_skipped_blank=ci_rows_skipped,
        source_filename=source_filename,
        sheet_name=sheet_name,
    )


# ── Scope file reader ──────────────────────────────────────────────────────────

_SCOPE_COL_ALIASES = {
    "assignment group": "assignment_group",
    "support group": "assignment_group",
    "assignmentgroup": "assignment_group",
    "supportgroup": "assignment_group",
    "functional track": "functional_track",
    "functionaltrack": "functional_track",
    "track": "functional_track",
    "in scope": "in_scope",
    "inscope": "in_scope",
    "scope": "in_scope",
}


def _normalize_col(raw: str) -> str:
    return raw.strip().lower().replace("_", " ").replace("-", " ")


def _parse_in_scope(value: Any) -> bool:
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in {"yes", "y", "true", "1", "in scope", "inscope"}


def parse_scope_file_rows(path: Path) -> list[dict[str, Any]]:
    """Read Assignment Group Scope file (single-header xlsx or csv).

    Expected columns (case-insensitive):
      - Assignment Group / Support Group
      - Functional Track
      - In Scope  (Yes / No)

    Returns list of dicts with keys: assignment_group, functional_track, in_scope.
    """
    ext = path.suffix.lower()
    raw_rows: list[dict[str, Any]] = []

    if ext == ".csv":
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                with path.open("r", encoding=encoding, newline="") as f:
                    reader = csv.DictReader(f)
                    raw_rows = [dict(row) for row in reader]
                break
            except UnicodeDecodeError:
                continue
    elif ext == ".xlsx":
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
        if len(all_rows) < 1:
            return []
        headers = [str(h).strip() if h is not None else f"_col_{i}" for i, h in enumerate(all_rows[0])]
        for row in all_rows[1:]:
            if all(v is None for v in row):
                continue
            raw_rows.append({headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))})
    else:
        raise ValueError(f"Unsupported scope file extension: {ext}")

    # Map column names → canonical keys
    result: list[dict[str, Any]] = []
    for raw in raw_rows:
        mapped: dict[str, Any] = {}
        for col_name, value in raw.items():
            canonical = _SCOPE_COL_ALIASES.get(_normalize_col(col_name))
            if canonical:
                mapped[canonical] = value
        result.append(mapped)
    return result


# ── Assignment Group Scope loader ─────────────────────────────────────────────

def load_assignment_group_scope(
    db: Session,
    project_id: UUID,
    client_id: UUID,
    scope_rows: list[dict[str, Any]],
    source_filename: str,
) -> ScopeLoadResult:
    """Upsert assignment_group_scope from scope file rows. Does not touch tickets."""
    groups_loaded = 0
    groups_in_scope = 0
    groups_out_of_scope = 0
    groups_skipped = 0
    seen_keys: set[str] = set()

    for raw in scope_rows:
        assignment_group = _str_or_none(raw.get("assignment_group"))
        if not assignment_group:
            groups_skipped += 1
            continue

        group_key = normalize_match_key(assignment_group)
        if group_key in seen_keys:
            continue
        seen_keys.add(group_key)

        functional_track = _str_or_none(raw.get("functional_track"))
        is_in_scope = _parse_in_scope(raw.get("in_scope"))

        db.execute(
            pg_insert(AssignmentGroupScope)
            .values(
                id=uuid4(),
                client_id=client_id,
                project_id=project_id,
                assignment_group=assignment_group,
                assignment_group_key=group_key,
                is_in_scope=is_in_scope,
                functional_track=functional_track,
                source="cmdb",
                source_filename=source_filename,
            )
            .on_conflict_do_update(
                index_elements=["project_id", "assignment_group_key"],
                set_={
                    "assignment_group": assignment_group,
                    "is_in_scope": is_in_scope,
                    "functional_track": functional_track,
                    "source": "cmdb",
                    "source_filename": source_filename,
                },
            )
        )

        groups_loaded += 1
        if is_in_scope:
            groups_in_scope += 1
        else:
            groups_out_of_scope += 1

    db.commit()

    return ScopeLoadResult(
        groups_loaded=groups_loaded,
        groups_in_scope=groups_in_scope,
        groups_out_of_scope=groups_out_of_scope,
        groups_skipped_blank=groups_skipped,
        source_filename=source_filename,
    )


# ── Ticket enrichment (manual, called explicitly) ────────────────────────────

def enrich_tickets_from_cmdb(db: Session, project_id: UUID) -> EnrichResult:
    """Copy CI-level fields from application_inventory_items onto matched tickets.

    Match: lower(trim(tickets.business_service))
         = lower(trim(application_inventory_items.business_service_ci_name))

    Skips tickets where business_service is NULL or blank.
    Also sets tickets.application_inventory_id (FK).
    """
    set_parts = ", ".join(f"{col} = ci.{col}" for col in _DENORM_FIELDS)
    result = db.execute(
        text(
            "UPDATE tickets t "
            f"SET application_inventory_id = ci.id, {set_parts} "
            "FROM application_inventory_items ci "
            "WHERE t.project_id = :p "
            "AND ci.project_id = :p "
            "AND t.business_service IS NOT NULL "
            "AND btrim(t.business_service) != '' "
            "AND lower(btrim(t.business_service)) = lower(btrim(ci.business_service_ci_name))"
        ),
        {"p": str(project_id)},
    )
    db.commit()

    enriched = result.rowcount if result.rowcount != -1 else 0
    in_scope = int(
        db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.project_id == project_id, Ticket.is_in_scope.is_(True)
            )
        )
        or 0
    )
    total = int(
        db.scalar(select(func.count(Ticket.id)).where(Ticket.project_id == project_id)) or 0
    )
    return EnrichResult(
        tickets_enriched=enriched,
        tickets_in_scope=in_scope,
        tickets_out_of_scope=total - in_scope,
        total_tickets=total,
    )


# ── Summary ────────────────────────────────────────────────────────────────────

def get_inventory_summary(db: Session, project_id: UUID) -> dict[str, Any]:
    total_ci = int(
        db.scalar(
            select(func.count(ApplicationInventoryItem.id)).where(
                ApplicationInventoryItem.project_id == project_id
            )
        )
        or 0
    )
    total_groups = int(
        db.scalar(
            select(func.count(AssignmentGroupScope.id)).where(
                AssignmentGroupScope.project_id == project_id
            )
        )
        or 0
    )
    in_scope_groups = int(
        db.scalar(
            select(func.count(AssignmentGroupScope.id)).where(
                AssignmentGroupScope.project_id == project_id,
                AssignmentGroupScope.is_in_scope.is_(True),
            )
        )
        or 0
    )
    tickets_enriched = int(
        db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.project_id == project_id,
                Ticket.application_inventory_id.is_not(None),
            )
        )
        or 0
    )
    tickets_in_scope = int(
        db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.project_id == project_id, Ticket.is_in_scope.is_(True)
            )
        )
        or 0
    )
    total_tickets = int(
        db.scalar(select(func.count(Ticket.id)).where(Ticket.project_id == project_id)) or 0
    )
    return {
        "total_ci": total_ci,
        "total_groups": total_groups,
        "in_scope_groups": in_scope_groups,
        "out_of_scope_groups": total_groups - in_scope_groups,
        "tickets_enriched": tickets_enriched,
        "tickets_in_scope": tickets_in_scope,
        "tickets_out_of_scope": total_tickets - tickets_in_scope,
        "total_tickets": total_tickets,
    }


# ── Scope template generator ───────────────────────────────────────────────────

def generate_scope_template_xlsx() -> bytes:
    """Generate a minimal xlsx template for the Assignment Group Scope file."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Assignment Group Scope"
    ws.append(["Assignment Group", "Functional Track", "In Scope"])
    ws.append(["Example Group Name", "Enterprise Apps & RPA", "Yes"])
    ws.append(["Another Group", "SAP", "No"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
