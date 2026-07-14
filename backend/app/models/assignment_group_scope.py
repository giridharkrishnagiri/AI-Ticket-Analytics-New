from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UuidPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project import Project


class AssignmentGroupScope(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Authoritative, editable per-assignment-group scope.

    One row per (project, assignment_group). Seeded from the CMDB / Application
    Inventory and editable online in Maintenance. `is_in_scope` here drives the
    denormalized `tickets.is_in_scope` flag. Group-level attributes (functional
    track) live here because one assignment group maps to many CMDB CIs.
    """

    __tablename__ = "assignment_group_scope"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "assignment_group_key",
            name="uq_assignment_group_scope_project_key",
        ),
        Index("ix_assignment_group_scope_project_id", "project_id"),
        Index("ix_assignment_group_scope_project_inscope", "project_id", "is_in_scope"),
        Index("ix_assignment_group_scope_key", "assignment_group_key"),
    )

    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    assignment_group: Mapped[str] = mapped_column(Text, nullable=False)
    assignment_group_key: Mapped[str] = mapped_column(Text, nullable=False)
    functional_track: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_in_scope: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)  # "cmdb" | "manual"
    source_filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    project: Mapped[Project] = relationship(back_populates="assignment_group_scopes")
