"""Bind immutable submission packages to the reviewed project state."""

import sqlalchemy as sa

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.add_column("document_exports", sa.Column("package_revision", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("document_exports", "package_revision")
