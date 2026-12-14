"""add pricing plans

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 13:35:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pricing_plans",
        sa.Column("plan_key", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="USD"),
        sa.Column("monthly_price_usd", sa.Numeric(precision=10, scale=2), nullable=False, server_default="0"),
        sa.Column("yearly_price_usd", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("monthly_word_limit", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("per_input_word_limit", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("features", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pricing_plans")),
        sa.UniqueConstraint("plan_key", name="uq_pricing_plans_plan_key"),
    )
    op.create_index("ix_pricing_plans_active_order", "pricing_plans", ["is_active", "sort_order"], unique=False)
    op.create_index(op.f("ix_pricing_plans_is_active"), "pricing_plans", ["is_active"], unique=False)

    op.execute(
        """
        INSERT INTO pricing_plans
          (id, plan_key, name, description, currency, monthly_price_usd, yearly_price_usd,
           monthly_word_limit, per_input_word_limit, features, is_active, sort_order)
        VALUES
          ('11111111-1111-4111-8111-111111111111', 'free', 'Free', 'Starter access for testing', 'USD', 0, 0,
           5000, 1000, '["Core editor","Research projects","Community support"]'::jsonb, true, 0),
          ('22222222-2222-4222-8222-222222222222', 'basic', 'Basic', 'Entry plan for individual researchers', 'USD', 12, 58,
           15000, 1500, '["All AI models","Proofread support","Unlimited alternatives"]'::jsonb, true, 1),
          ('33333333-3333-4333-8333-333333333333', 'pro', 'Pro', 'Popular plan for serious writing workflows', 'USD', 19, 91,
           50000, 3000, '["All AI models","Premium writing engine","Priority generation"]'::jsonb, true, 2),
          ('44444444-4444-4444-8444-444444444444', 'advanced', 'Advanced', 'High-volume plan for teams and labs', 'USD', 39, 187,
           200000, 5000, '["All AI models","Premium engine","Highest limits"]'::jsonb, true, 3)
        ON CONFLICT (plan_key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_pricing_plans_is_active"), table_name="pricing_plans")
    op.drop_index("ix_pricing_plans_active_order", table_name="pricing_plans")
    op.drop_table("pricing_plans")
