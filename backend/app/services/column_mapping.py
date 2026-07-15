"""Column mapping service.

Manages the column_mappings table: one row per (ticket_type, target_col) pair.
source_col is the raw column name from the uploaded file; None means unmapped.

Workflow:
  1. get_target_columns()          → static list of all mappable ticket fields
  2. get_source_columns(db, batch) → JSONB key discovery from raw rows
  3. get_mapping(db, ticket_type)  → current saved mapping rows
  4. auto_suggest(target_cols, source_cols) → best-guess matches
  5. save_mapping(db, ...)         → upsert mapping rows
  6. get_mapping_dict(db, ...)     → {target_col: source_col} for normalization
  7. seed_defaults(db)             → populate from mapping.py if table is empty
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import ColumnMapping, TicketRawRow


# ── Canonical list of target columns users can map ───────────────────────────
# Excludes: system PKs, FKs, ingested_at, record_updated_at, is_in_scope,
#   out_of_scope_reason, CMDB-enriched cols, ML-derived cols.

@dataclass
class TargetColumnMeta:
    col: str
    label: str
    required: bool
    order: int
    section: str


TARGET_COLUMNS: list[TargetColumnMeta] = [
    # ── Identification ──────────────────────────────────────────────────────
    TargetColumnMeta("ticket_number",          "Ticket Number",              True,  1,  "Identification"),
    TargetColumnMeta("short_description",      "Short Description",          False, 2,  "Identification"),
    TargetColumnMeta("description",            "Description",                False, 3,  "Identification"),
    TargetColumnMeta("source_system",          "Source System",              False, 4,  "Identification"),

    # ── Dates ───────────────────────────────────────────────────────────────
    TargetColumnMeta("created_at",             "Created At",                 True,  10, "Dates"),
    TargetColumnMeta("resolved_at",            "Resolved At",                False, 11, "Dates"),
    TargetColumnMeta("closed_at",              "Closed At",                  False, 12, "Dates"),
    TargetColumnMeta("due_at",                 "Due At",                     False, 13, "Dates"),
    TargetColumnMeta("updated_at",             "Updated At",                 False, 14, "Dates"),

    # ── Classification ──────────────────────────────────────────────────────
    TargetColumnMeta("state",                  "State / Status",             False, 20, "Classification"),
    TargetColumnMeta("priority",               "Priority",                   False, 21, "Classification"),
    TargetColumnMeta("urgency",                "Urgency",                    False, 22, "Classification"),
    TargetColumnMeta("impact",                 "Impact",                     False, 23, "Classification"),
    TargetColumnMeta("category",               "Category",                   False, 24, "Classification"),
    TargetColumnMeta("subcategory",            "Subcategory",                False, 25, "Classification"),
    TargetColumnMeta("catalog_item",           "Catalog Item",               False, 26, "Classification"),
    TargetColumnMeta("catalog_item_name",      "Catalog Item Name",          False, 27, "Classification"),
    TargetColumnMeta("service_offering",       "Service Offering",           False, 28, "Classification"),

    # ── Service / CI ────────────────────────────────────────────────────────
    TargetColumnMeta("business_service",       "Business Service",           False, 30, "Service / CI"),
    TargetColumnMeta("cmdb_ci",                "CMDB CI",                    False, 31, "Service / CI"),
    TargetColumnMeta("application",            "Application",                False, 32, "Service / CI"),

    # ── Assignment ──────────────────────────────────────────────────────────
    TargetColumnMeta("assignment_group",       "Assignment Group",           True,  40, "Assignment"),
    TargetColumnMeta("assigned_to",            "Assigned To",                False, 41, "Assignment"),

    # ── People ──────────────────────────────────────────────────────────────
    TargetColumnMeta("requester",              "Requester / Caller",         False, 50, "People"),
    TargetColumnMeta("opened_by",              "Opened By",                  False, 51, "People"),
    TargetColumnMeta("created_by",             "Created By",                 False, 52, "People"),
    TargetColumnMeta("created_channel",        "Channel / Contact Type",     False, 53, "People"),

    # ── Metrics ─────────────────────────────────────────────────────────────
    TargetColumnMeta("business_duration_seconds", "Business Duration (sec)", False, 60, "Metrics"),
    TargetColumnMeta("reassignment_count",     "Reassignment Count",         False, 61, "Metrics"),
    TargetColumnMeta("reopen_count",           "Reopen Count",               False, 62, "Metrics"),
    TargetColumnMeta("sla_breached",           "SLA Breached (true/false)",  False, 63, "Metrics"),

    # ── Other ───────────────────────────────────────────────────────────────
    TargetColumnMeta("vendor",                 "Vendor",                     False, 70, "Other"),
]

_TARGET_BY_COL: dict[str, TargetColumnMeta] = {t.col: t for t in TARGET_COLUMNS}


# ── Default mappings seeded from mapping.py ──────────────────────────────────

_SEED_INCIDENT: dict[str, str] = {
    "ticket_number":            "number",
    "short_description":        "short_description",
    "description":              "description",
    "state":                    "state",
    "priority":                 "priority",
    "urgency":                  "urgency",
    "impact":                   "impact",
    "category":                 "category",
    "subcategory":              "subcategory",
    "business_service":         "business_service",
    "cmdb_ci":                  "cmdb_ci",
    "assignment_group":         "assignment_group",
    "assigned_to":              "assigned_to",
    "requester":                "caller_id",
    "opened_by":                "opened_by",
    "created_at":               "sys_created_on",
    "resolved_at":              "resolved_at",
    "closed_at":                "closed_at",
    "business_duration_seconds":"business_stc",
    "reassignment_count":       "reassignment_count",
    "reopen_count":             "reopen_count",
    "vendor":                   "scr_vendor",
}

_SEED_SC_TASK: dict[str, str] = {
    "ticket_number":            "number",
    "short_description":        "short_description",
    "description":              "description",
    "state":                    "state",
    "priority":                 "priority",
    "business_service":         "business_service",
    "cmdb_ci":                  "cmdb_ci",
    "application":              "cmdb_ci_business_app",
    "assignment_group":         "assignment_group",
    "assigned_to":              "assigned_to",
    "requester":                "request.requested_for",
    "created_by":               "sys_created_by",
    "created_channel":          "contact_type",
    "created_at":               "sys_created_on",
    "closed_at":                "closed_at",
    "business_duration_seconds":"business_duration",
    "reassignment_count":       "reassignment_count",
    "sla_breached":             "made_sla",
    "category":                 "sc_catalog",
    "catalog_item_name":        "cat_item.name",
    "vendor":                   "u_vendor",
}

_SEEDS: dict[str, dict[str, str]] = {
    "INCIDENT": _SEED_INCIDENT,
    "SERVICE_CATALOG_TASK": _SEED_SC_TASK,
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalise(s: str) -> str:
    """Lowercase, strip, collapse spaces/underscores/dots to single space."""
    return re.sub(r"[\s_.\-]+", " ", s.strip().lower())


def _auto_suggest_one(target_meta: TargetColumnMeta, source_cols: list[str]) -> str | None:
    """Return best-matching source column for a target field, or None."""
    target_norm = _normalise(target_meta.col)
    target_label_norm = _normalise(target_meta.label)

    # 1. Exact normalised match on col name
    for sc in source_cols:
        if _normalise(sc) == target_norm:
            return sc

    # 2. Exact normalised match on label
    for sc in source_cols:
        if _normalise(sc) == target_label_norm:
            return sc

    # 3. Target col name is a substring of source col (or vice-versa)
    for sc in source_cols:
        sc_norm = _normalise(sc)
        if target_norm in sc_norm or sc_norm in target_norm:
            return sc

    return None


# ── Public API ────────────────────────────────────────────────────────────────

def get_target_columns() -> list[dict[str, Any]]:
    """Return metadata for all mappable target columns."""
    return [
        {
            "col": t.col,
            "label": t.label,
            "required": t.required,
            "order": t.order,
            "section": t.section,
        }
        for t in TARGET_COLUMNS
    ]


def get_source_columns(db: Session, batch_id: UUID) -> list[str]:
    """Sample JSONB keys from ticket_raw_rows for the given batch."""
    rows = db.scalars(
        select(TicketRawRow.raw_data)
        .where(TicketRawRow.upload_batch_id == batch_id)
        .limit(20)
    ).all()

    keys: set[str] = set()
    for raw in rows:
        if isinstance(raw, dict):
            keys.update(raw.keys())

    return sorted(keys)


def get_mapping(db: Session, ticket_type: str) -> list[dict[str, Any]]:
    """Return all mapping rows for a ticket type, including unmapped targets."""
    saved: dict[str, str | None] = {}
    for row in db.scalars(
        select(ColumnMapping).where(ColumnMapping.ticket_type == ticket_type.upper())
    ).all():
        saved[row.target_col] = row.source_col

    result = []
    for t in TARGET_COLUMNS:
        result.append({
            "target_col": t.col,
            "label": t.label,
            "required": t.required,
            "section": t.section,
            "order": t.order,
            "source_col": saved.get(t.col),
        })
    return result


def auto_suggest(ticket_type: str, source_cols: list[str]) -> list[dict[str, Any]]:
    """Return auto-suggested mapping rows for a ticket type + source columns.

    First tries the seeded defaults for known types; falls back to fuzzy name
    matching for unknown types (CHANGE, PROBLEM, etc.).
    """
    seed = _SEEDS.get(ticket_type.upper(), {})
    result = []
    for t in TARGET_COLUMNS:
        # Prefer seed, then fuzzy match
        suggestion = seed.get(t.col) or _auto_suggest_one(t, source_cols)
        # Only suggest if the suggested source col is actually present in the file
        if suggestion and suggestion not in source_cols:
            suggestion = None
        result.append({
            "target_col": t.col,
            "label": t.label,
            "required": t.required,
            "section": t.section,
            "order": t.order,
            "source_col": suggestion,
        })
    return result


def save_mapping(
    db: Session,
    ticket_type: str,
    rows: list[dict[str, str | None]],
) -> int:
    """Upsert mapping rows for a ticket type. rows = [{target_col, source_col}]."""
    ticket_type = ticket_type.strip().upper()
    count = 0
    for row in rows:
        target_col = row.get("target_col", "").strip()
        source_col = (row.get("source_col") or "").strip() or None
        if not target_col:
            continue

        meta = _TARGET_BY_COL.get(target_col)
        label = meta.label if meta else target_col
        is_required = meta.required if meta else False
        sort_order = meta.order if meta else 999

        db.execute(
            pg_insert(ColumnMapping)
            .values(
                id=uuid4(),
                ticket_type=ticket_type,
                target_col=target_col,
                source_col=source_col,
                display_label=label,
                is_required=is_required,
                sort_order=sort_order,
            )
            .on_conflict_do_update(
                index_elements=["ticket_type", "target_col"],
                set_={"source_col": source_col, "display_label": label},
            )
        )
        count += 1

    db.commit()
    return count


def get_mapping_dict(db: Session, ticket_type: str) -> dict[str, str]:
    """Return {target_col: source_col} for use in copy-to-target.

    Falls back to built-in seed mapping if the DB has no rows for this type.
    """
    rows = db.scalars(
        select(ColumnMapping).where(
            ColumnMapping.ticket_type == ticket_type.upper(),
            ColumnMapping.source_col.is_not(None),
        )
    ).all()

    if rows:
        return {r.target_col: r.source_col for r in rows}

    # Fallback: seed defaults (not yet saved to DB)
    return dict(_SEEDS.get(ticket_type.upper(), {}))


def seed_defaults(db: Session) -> dict[str, int]:
    """Populate column_mappings from built-in seeds if the table is empty."""
    existing = db.scalar(select(text("COUNT(*)")).select_from(ColumnMapping))
    if existing and existing > 0:
        return {"skipped": True, "existing_rows": existing}

    total = 0
    for ticket_type, mapping in _SEEDS.items():
        rows = [{"target_col": t, "source_col": s} for t, s in mapping.items()]
        total += save_mapping(db, ticket_type, rows)

    return {"seeded": total}
