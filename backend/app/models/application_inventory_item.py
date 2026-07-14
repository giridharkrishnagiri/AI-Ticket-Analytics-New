from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UuidPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.ticket import Ticket


class ApplicationInventoryItem(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """CMDB / Application Inventory row, keyed by Business Service CI Name (CI-level)."""

    __tablename__ = "application_inventory_items"
    __table_args__ = (
        Index("ix_application_inventory_project_id", "project_id"),
        Index(
            "ix_application_inventory_project_business_service",
            "project_id",
            "business_service_ci_name",
        ),
        Index(
            "ix_application_inventory_project_assignment_group",
            "project_id",
            "assignment_group",
        ),
        Index(
            "ix_application_inventory_project_parent_app",
            "project_id",
            "parent_application_name",
        ),
        Index("ix_application_inventory_project_scope_status", "project_id", "scope_status"),
        Index("ix_application_inventory_project_is_current", "project_id", "is_current"),
    )

    project_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    application_number_apm: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_application_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    assignment_group: Mapped[str | None] = mapped_column(Text, nullable=True)
    assignment_group_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    business_service_ci_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    support_lead: Mapped[str | None] = mapped_column(Text, nullable=True)
    functional_track: Mapped[str | None] = mapped_column(Text, nullable=True)
    ams_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    supported_by_vendor: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_entitlement: Mapped[str | None] = mapped_column(Text, nullable=True)
    sap_non_sap: Mapped[str | None] = mapped_column(Text, nullable=True)
    hosting_env: Mapped[str | None] = mapped_column(Text, nullable=True)
    architecture_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    business_critical: Mapped[str | None] = mapped_column(Text, nullable=True)
    install_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope_status: Mapped[str] = mapped_column(Text, nullable=False, default="unknown")
    active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cmdb_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    source_filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_sheet_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    project: Mapped[Project] = relationship(back_populates="application_inventory_items")
    tickets: Mapped[list[Ticket]] = relationship(back_populates="application_inventory_item")
