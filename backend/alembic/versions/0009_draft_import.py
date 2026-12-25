"""Record completed project draft imports."""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.add_column("source_documents", sa.Column("imported_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("source_documents", "imported_at")
