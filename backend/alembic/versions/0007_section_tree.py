"""Keep existing sections at the root of their project."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.add_column("research_sections", sa.Column("parent_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_section_parent", "research_sections", "research_sections", ["parent_id"], ["id"])
    op.create_index("ix_research_sections_parent_id", "research_sections", ["parent_id"])


def downgrade() -> None:
    op.drop_column("research_sections", "parent_id")
