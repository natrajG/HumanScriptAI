"""Distinguish evidence from optional project inputs."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.add_column("source_documents", sa.Column("purpose", sa.String(20), nullable=False, server_default="evidence"))
    op.execute("UPDATE source_documents SET purpose = 'style' WHERE is_style_reference")
    op.add_column("source_documents", sa.Column("outline_data", JSONB(), nullable=True))


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM source_documents WHERE purpose NOT IN ('style', 'evidence')) THEN
            RAISE EXCEPTION 'Remove non-evidence project inputs before reverting document purposes';
          END IF;
        END $$
    """)
    op.drop_column("source_documents", "outline_data")
    op.drop_column("source_documents", "purpose")
