"""Project collections, scoped chat and saved evidence notes."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0010"
down_revision = "0009"


def identity():
    return (
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def upgrade() -> None:
    op.create_table(
        "source_sets", *identity(),
        sa.Column("project_id", sa.UUID(), sa.ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("source_ids", JSONB(), nullable=False),
    )
    op.create_index("ix_source_sets_project_id", "source_sets", ["project_id"])
    op.create_table(
        "source_messages", *identity(),
        sa.Column("thread_id", sa.UUID(), sa.ForeignKey("source_sets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(30), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("claims", JSONB(), nullable=False),
        sa.Column("note_ids", JSONB(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_source_messages_thread_id", "source_messages", ["thread_id"])


def downgrade() -> None:
    op.drop_table("source_messages")
    op.drop_table("source_sets")
