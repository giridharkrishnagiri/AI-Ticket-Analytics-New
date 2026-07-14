"""Source-column -> normalized ticket-field mapping and value parsing.

Default mappings are matched to the real ServiceNow exports for this project
(incident and service catalog task). Mapping maps ticket_field -> raw_column.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

# ticket_field -> raw source column name
DEFAULT_INCIDENT_MAPPING: dict[str, str] = {
    "ticket_number": "number",
    "short_description": "short_description",
    "description": "description",
    "state": "state",
    "priority": "priority",
    "urgency": "urgency",
    "impact": "impact",
    "category": "category",
    "subcategory": "subcategory",
    "business_service": "business_service",
    "cmdb_ci": "cmdb_ci",
    "assignment_group": "assignment_group",
    "assigned_to": "assigned_to",
    "requester": "caller_id",
    "opened_by": "opened_by",
    "created_at": "sys_created_on",
    "resolved_at": "resolved_at",
    "closed_at": "closed_at",
    "business_duration_seconds": "business_stc",
    "reassignment_count": "reassignment_count",
    "reopen_count": "reopen_count",
    "vendor": "scr_vendor",
}

DEFAULT_SC_TASK_MAPPING: dict[str, str] = {
    "ticket_number": "number",
    "short_description": "short_description",
    "description": "description",
    "state": "state",
    "priority": "priority",
    "business_service": "business_service",
    "cmdb_ci": "cmdb_ci",
    "application": "cmdb_ci_business_app",
    "assignment_group": "assignment_group",
    "assigned_to": "assigned_to",
    "requester": "request.requested_for",
    "created_by": "sys_created_by",
    "created_channel": "contact_type",
    "created_at": "sys_created_on",
    "closed_at": "closed_at",
    "business_duration_seconds": "business_duration",
    "reassignment_count": "reassignment_count",
    "sla_breached": "made_sla",
    "category": "sc_catalog",
    "catalog_item_name": "cat_item.name",
    "vendor": "u_vendor",
}

DEFAULT_MAPPINGS: dict[str, dict[str, str]] = {
    "INCIDENT": DEFAULT_INCIDENT_MAPPING,
    "SERVICE_CATALOG_TASK": DEFAULT_SC_TASK_MAPPING,
}

DATE_FIELDS = {"created_at", "resolved_at", "closed_at", "due_at", "updated_at"}
INT_FIELDS = {"business_duration_seconds", "reopen_count", "reassignment_count"}
BOOL_FIELDS = {"sla_breached"}

# String columns with length limits (Text columns are unlimited and omitted here).
FIELD_MAXLEN: dict[str, int] = {
    "ticket_number": 255,
    "source_system": 120,
    "state": 120,
    "priority": 80,
    "urgency": 80,
    "impact": 80,
    "application": 255,
    "business_service": 255,
    "cmdb_ci": 255,
    "assignment_group": 255,
    "assigned_to": 255,
    "requester": 255,
    "opened_by": 255,
    "created_by": 255,
    "created_channel": 255,
    "category": 255,
    "subcategory": 255,
    "catalog_item": 255,
    "service_offering": 255,
}

_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
)
_TRUE_VALUES = {"true", "yes", "y", "1", "t"}
_FALSE_VALUES = {"false", "no", "n", "0", "f"}


def text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).replace("\xa0", " ").strip()
    return text or None


def parse_datetime(value: Any) -> datetime | None:
    text = text_or_none(value)
    if text is None:
        return None
    text = text.split(".")[0] if "." in text and text.count(":") >= 2 else text
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).replace(tzinfo=UTC)
    except ValueError:
        return None


def parse_int(value: Any) -> int | None:
    text = text_or_none(value)
    if text is None:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def parse_bool(value: Any) -> bool | None:
    text = text_or_none(value)
    if text is None:
        return None
    lowered = text.casefold()
    if lowered in _TRUE_VALUES:
        return True
    if lowered in _FALSE_VALUES:
        return False
    return None


def normalize_match_key(value: Any) -> str | None:
    text = text_or_none(value)
    if text is None:
        return None
    return re.sub(r"\s+", " ", text).strip().casefold() or None


def convert_field(field: str, value: Any) -> Any:
    if field in DATE_FIELDS:
        return parse_datetime(value)
    if field in INT_FIELDS:
        return parse_int(value)
    if field in BOOL_FIELDS:
        return parse_bool(value)
    text = text_or_none(value)
    if text is None:
        return None
    max_len = FIELD_MAXLEN.get(field)
    return text[:max_len] if max_len else text


def default_mapping_for(ticket_type: str) -> dict[str, str]:
    return DEFAULT_MAPPINGS.get(ticket_type.strip().upper(), {})
