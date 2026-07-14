from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UuidPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.application_inventory_item import ApplicationInventoryItem
    from app.models.assignment_group_scope import AssignmentGroupScope
    from app.models.client import Client
    from app.models.ticket import Ticket
    from app.models.upload_batch import UploadBatch


class Project(UuidPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("client_id", "code", name="uq_projects_client_code"),)

    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_incident_source_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    default_service_catalog_source_path: Mapped[str | None] = mapped_column(
        String(1024),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    client: Mapped[Client] = relationship(back_populates="projects")
    upload_batches: Mapped[list[UploadBatch]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    tickets: Mapped[list[Ticket]] = relationship(back_populates="project")
    application_inventory_items: Mapped[list[ApplicationInventoryItem]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    assignment_group_scopes: Mapped[list[AssignmentGroupScope]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
