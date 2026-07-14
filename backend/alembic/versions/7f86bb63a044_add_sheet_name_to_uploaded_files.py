"""add_sheet_name_to_uploaded_files

Revision ID: 7f86bb63a044
Revises: a42c7189713d
Create Date: 2026-07-14 21:15:22.587886

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7f86bb63a044'
down_revision: str | None = 'a42c7189713d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('uploaded_files', sa.Column('sheet_name', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('uploaded_files', 'sheet_name')
