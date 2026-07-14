"""drop period_type, month_key, snapshot_date from upload_batches

Bulk upload now creates one batch per file named "<file name> - <batch name>",
so period/month/snapshot inputs are removed. Batch uniqueness becomes
(project_id, batch_name).

Revision ID: 0002_drop_period
Revises: 10332ab7f547
Create Date: 2026-07-14

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_drop_period"
down_revision: str | None = "10332ab7f547"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_upload_batches_name", "upload_batches", type_="unique")
    op.drop_index("ix_upload_batches_month_key", table_name="upload_batches")
    op.drop_index("ix_upload_batches_period_type", table_name="upload_batches")
    op.drop_index("ix_upload_batches_snapshot_date", table_name="upload_batches")
    op.drop_column("upload_batches", "month_key")
    op.drop_column("upload_batches", "period_type")
    op.drop_column("upload_batches", "snapshot_date")
    op.create_unique_constraint(
        "uq_upload_batches_project_name",
        "upload_batches",
        ["project_id", "batch_name"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_upload_batches_project_name", "upload_batches", type_="unique")
    op.add_column(
        "upload_batches",
        sa.Column("snapshot_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "upload_batches",
        sa.Column(
            "period_type",
            sa.String(length=40),
            nullable=False,
            server_default="MONTHLY",
        ),
    )
    op.add_column(
        "upload_batches",
        sa.Column("month_key", sa.String(length=7), nullable=True),
    )
    op.create_index(
        "ix_upload_batches_snapshot_date", "upload_batches", ["snapshot_date"]
    )
    op.create_index(
        "ix_upload_batches_period_type", "upload_batches", ["period_type"]
    )
    op.create_index("ix_upload_batches_month_key", "upload_batches", ["month_key"])
    op.create_unique_constraint(
        "uq_upload_batches_name",
        "upload_batches",
        ["project_id", "month_key", "batch_name"],
    )
