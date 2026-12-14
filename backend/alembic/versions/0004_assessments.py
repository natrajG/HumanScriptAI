"""Immutable assessment snapshots, independent jobs, rubric versions and feedback."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = depends_on = None


def _base():
    return [
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade():
    op.create_table(
        "assessment_snapshots",
        *_base(),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("project_id", sa.UUID(), sa.ForeignKey("research_projects.id", ondelete="CASCADE"), index=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("source", JSONB(), nullable=False),
        sa.Column("segments", JSONB(), nullable=False),
        sa.Column("context", JSONB(), nullable=False),
        sa.Column("warnings", JSONB(), nullable=False),
    )
    op.create_table(
        "quality_rubrics",
        *_base(),
        sa.Column("version", sa.String(80), nullable=False, unique=True),
        sa.Column("definition", JSONB(), nullable=False),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_table(
        "assessment_jobs",
        *_base(),
        sa.Column(
            "snapshot_id",
            sa.UUID(),
            sa.ForeignKey("assessment_snapshots.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("engine", sa.String(20), nullable=False),
        sa.Column("engine_version", sa.String(80), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("configuration", JSONB(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("result", JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", "request_hash", name="uq_assessment_user_request"),
    )
    op.create_table(
        "assessment_feedback",
        *_base(),
        sa.Column(
            "job_id", sa.UUID(), sa.ForeignKey("assessment_jobs.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(80), nullable=False),
        sa.Column("verdict", sa.String(20), nullable=False),
        sa.Column("comment", sa.String(1000), nullable=False),
        sa.UniqueConstraint("job_id", "user_id", "finding_id", name="uq_assessment_feedback"),
    )


def downgrade():
    for name in ("assessment_feedback", "assessment_jobs", "quality_rubrics", "assessment_snapshots"):
        op.drop_table(name)
