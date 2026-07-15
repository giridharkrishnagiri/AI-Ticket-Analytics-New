from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class NormalizeRequest(BaseModel):
    project_id: UUID
    ticket_types: list[str] = Field(
        default_factory=lambda: ["INCIDENT", "SERVICE_CATALOG_TASK"]
    )


class NormalizeTypeResult(BaseModel):
    ticket_type: str
    raw_rows: int
    normalized: int
    skipped_no_ticket_number: int


class NormalizeResponse(BaseModel):
    project_id: UUID
    results: list[NormalizeTypeResult]
    in_scope: int
    out_of_scope: int


class ApplyScopeRequest(BaseModel):
    project_id: UUID


class ApplyScopeResponse(BaseModel):
    project_id: UUID
    in_scope: int
    out_of_scope: int


class ClearTicketsRequest(BaseModel):
    project_id: UUID
    ticket_type: str


class ClearTicketsResponse(BaseModel):
    project_id: UUID
    ticket_type: str
    tickets_deleted: int
