from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class UploadedFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    upload_batch_id: UUID
    project_id: UUID
    ticket_type: str
    original_filename: str
    saved_filename: str | None
    storage_path: str
    content_type: str | None
    size_bytes: int
    checksum_sha256: str | None
    status: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class UploadBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    month_key: str | None
    period_type: str
    snapshot_date: date | None
    batch_name: str
    source_system: str | None
    status: str
    uploaded_by: str | None
    file_count: int
    total_size_bytes: int
    description: str | None
    ticket_type: str | None = None
    uploaded_file_count: int | None = None
    raw_row_count: int | None = None
    normalized_at: datetime | None = None
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class UploadCreateResponse(BaseModel):
    batch: UploadBatchResponse
    files: list[UploadedFileResponse]
