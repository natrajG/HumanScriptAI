"""Optional full-thesis project details."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.add_column("research_projects", sa.Column("thesis_profile", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("research_projects", "thesis_profile")
