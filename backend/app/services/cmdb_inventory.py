"""CMDB / Application Inventory loading service.

File format: two-row header xlsx.
  Row 0  → column numbers (1, 2 … 140) — skipped
  Row 1  → actual column names used as keys
  Row 2+ → data

Processing steps
----------------
1. Parse rows, map CMDB column names → internal field names.
2. Wipe application_inventory_items for the project; bulk-insert fresh CI rows
   (skipping rows whose Business Service CI Name is blank).
3. Upsert assignment_group_scope from unique Support-group values.
4. apply_scope_flags  → updates tickets.is_in_scope from the group scope table.
5. enrich_tickets_from_cmdb → links tickets to CIs and denormalizes CI fields.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from openpyxl import load_workbook
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import ApplicationInventoryItem, AssignmentGroupScope, Project, Ticket
from app.services.mapping import normalize_match_key
from app.services.normalization import apply_scope_flags

# ── column mapping ────────────────────────────────────────────────────────────
# Maps the actual column header text in the CMDB xlsx → internal field name.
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
    "In Scope / Out of Scope": "scope_value",
}

# CI-level fields to denormalize onto tickets rows (must match both model column names)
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


# ── result dataclass ──────────────────────────────────────────────────────────
@dataclass
class CmdbLoadResult:
    ci_rows_loaded: int
    ci_rows_skipped_blank: int
    groups_loaded: int
    groups_in_scope: int
    groups_out_of_scope: int
    tickets_enriched: int
    tickets_in_scope: int
    tickets_out_of_scope: int
    total_tickets: int
    scope_counts: dict[str, int] = field(default_factory=dict)


# ── parsing helpers ───────────────────────────────────────────────────────────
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


def _parse_scope_status(raw: Any) -> str:
    """Normalise 'In scope' / 'Out of scope' to 'in_scope' / 'out_of_scope'."""
    if raw is None:
        return "unknown"
    s = str(raw).strip().lower()
    if s == "in scope":
        return "in_scope"
    if s == "out of scope":
        return "out_of_scope"
    return "unknown"


# ── file reader ───────────────────────────────────────────────────────────────
def iter_cmdb_rows(path: Path, sheet_name: str | None = None) -> list[dict[str, Any]]:
    """Return list of dicts keyed by actual column names (row 1 of the workbook).

    Row 0 contains column numbers (1, 2 … 140) and is skipped.
    """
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

    # row 0 = column numbers → skip; row 1 = actual headers
    raw_headers = all_rows[1]
    headers = [
        str(h).strip() if h is not None else f"_col_{i}"
        for i, h in enumerate(raw_headers)
    ]

    result: list[dict[str, Any]] = []
    for row in all_rows[2:]:
        if all(v is None for v in row):
            continue
        result.append(
            {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
        )
    return result


def list_cmdb_sheets(path: Path) -> list[str]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


# ── main loader ───────────────────────────────────────────────────────────────
def load_cmdb_into_db(
    db: Session,
    project_id: UUID,
    client_id: UUID,
    cmdb_rows: list[dict[str, Any]],
    source_filename: str,
    sheet_name: str | None = None,
) -> CmdbLoadResult:
    """Full reload: wipe CIs, upsert groups, apply scope, enrich tickets."""

    # 1. Clear existing CI rows for this project (full reload semantics)
    db.execute(
        delete(ApplicationInventoryItem).where(
            ApplicationInventoryItem.project_id == project_id
        )
    )
    db.flush()

    # 2. Process CMDB rows
    # group_key → group metadata dict (first seen wins for scope/functional_track)
    group_scope: dict[str, dict[str, Any]] = {}
    ci_insert_rows: list[dict[str, Any]] = []
    ci_rows_skipped = 0
    seen_ci_keys: set[str] = set()

    for file_row_num, raw_row in enumerate(cmdb_rows, start=3):
        # map CMDB column → internal field
        mapped: dict[str, Any] = {
            field_name: _str_or_none(raw_row.get(cmdb_col))
            for cmdb_col, field_name in _CI_COLUMN_MAP.items()
        }
        scope_status = _parse_scope_status(raw_row.get("In Scope / Out of Scope"))
        mapped["scope_status"] = scope_status

        # assignment_group_scope: accumulate one entry per unique support group
        support_group = mapped.get("assignment_group")
        if support_group:
            group_key = normalize_match_key(support_group)
            if group_key not in group_scope:
                group_scope[group_key] = {
                    "assignment_group": support_group,
                    "assignment_group_key": group_key,
                    "is_in_scope": scope_status == "in_scope",
                    "functional_track": mapped.get("functional_track"),
                    "source": "cmdb",
                    "source_filename": source_filename,
                }

        # application_inventory_items: only for non-blank CI name
        ci_name = mapped.get("business_service_ci_name")
        if not ci_name:
            ci_rows_skipped += 1
            continue

        ci_key = ci_name.lower().strip()
        if ci_key in seen_ci_keys:
            continue  # dedup within file
        seen_ci_keys.add(ci_key)

        cmdb_payload = {k: _to_json_safe(v) for k, v in raw_row.items()}

        ci_insert_rows.append(
            {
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
                "scope_status": scope_status,
                "is_current": True,
                "source_filename": source_filename,
                "source_sheet_name": sheet_name,
                "source_row_number": file_row_num,
                "cmdb_payload": cmdb_payload,
            }
        )

    # 3. Bulk-insert CI rows
    if ci_insert_rows:
        db.execute(insert(ApplicationInventoryItem), ci_insert_rows)

    # 4. Upsert assignment_group_scope
    for gdata in group_scope.values():
        db.execute(
            pg_insert(AssignmentGroupScope)
            .values(
                id=uuid4(),
                client_id=client_id,
                project_id=project_id,
                assignment_group=gdata["assignment_group"],
                assignment_group_key=gdata["assignment_group_key"],
                is_in_scope=gdata["is_in_scope"],
                functional_track=gdata["functional_track"],
                source=gdata["source"],
                source_filename=gdata["source_filename"],
            )
            .on_conflict_do_update(
                index_elements=["project_id", "assignment_group_key"],
                set_={
                    "assignment_group": gdata["assignment_group"],
                    "is_in_scope": gdata["is_in_scope"],
                    "functional_track": gdata["functional_track"],
                    "source": gdata["source"],
                    "source_filename": gdata["source_filename"],
                },
            )
        )

    db.commit()

    # 5. Apply scope flags (is_in_scope on tickets)
    scope_counts = apply_scope_flags(db, project_id)

    # 6. Enrich tickets with CI-level denormalized fields
    tickets_enriched = _enrich_tickets_from_cmdb(db, project_id)

    in_scope_groups = sum(1 for g in group_scope.values() if g["is_in_scope"])

    total_tickets = int(
        db.scalar(
            select(func.count(Ticket.id)).where(Ticket.project_id == project_id)
        )
        or 0
    )

    return CmdbLoadResult(
        ci_rows_loaded=len(ci_insert_rows),
        ci_rows_skipped_blank=ci_rows_skipped,
        groups_loaded=len(group_scope),
        groups_in_scope=in_scope_groups,
        groups_out_of_scope=len(group_scope) - in_scope_groups,
        tickets_enriched=tickets_enriched,
        tickets_in_scope=scope_counts["in_scope"],
        tickets_out_of_scope=scope_counts["out_of_scope"],
        total_tickets=total_tickets,
        scope_counts=scope_counts,
    )


# ── ticket enrichment ─────────────────────────────────────────────────────────
def _enrich_tickets_from_cmdb(db: Session, project_id: UUID) -> int:
    """Link tickets to their CI row and copy denormalized fields.

    Match condition: lower(trim(tickets.business_service))
                   = lower(trim(application_inventory_items.business_service_ci_name))
    Skips tickets where business_service is NULL or blank.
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
    return result.rowcount if result.rowcount != -1 else 0


# ── summary helper ────────────────────────────────────────────────────────────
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
                Ticket.project_id == project_id,
                Ticket.is_in_scope.is_(True),
            )
        )
        or 0
    )
    total_tickets = int(
        db.scalar(select(func.count(Ticket.id)).where(Ticket.project_id == project_id))
        or 0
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
