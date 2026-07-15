from __future__ import annotations

from sqlalchemy import Boolean, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UuidPrimaryKeyMixin


class ColumnMapping(UuidPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "column_mappings"
    __table_args__ = (
        UniqueConstraint("ticket_type", "target_col", name="uq_column_mappings_type_target"),
    )

    ticket_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    target_col: Mapped[str] = mapped_column(String(255), nullable=False)
    source_col: Mapped[str | None] = mapped_column(String(255), nullable=True)
    display_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
