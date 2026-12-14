"""trial fields and billing payments

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 14:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("subscriptions", sa.Column("trial_used", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.execute(
        """
        UPDATE subscriptions
        SET status='trialing',
            trial_used=true,
            trial_ends_at=NOW() + INTERVAL '14 days'
        WHERE plan='free' AND status='active' AND trial_ends_at IS NULL;
        """
    )
    op.create_table(
        "billing_payments",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("subscription_id", sa.UUID(), nullable=True),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("plan_key", sa.String(length=30), nullable=False),
        sa.Column("billing_cycle", sa.String(length=10), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_usd", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_order_id", sa.String(length=80), nullable=False),
        sa.Column("provider_payment_id", sa.String(length=80), nullable=True),
        sa.Column("provider_signature", sa.String(length=255), nullable=True),
        sa.Column("provider_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscriptions.id"], name=op.f("fk_billing_payments_subscription_id_subscriptions"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_billing_payments_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_payments")),
        sa.UniqueConstraint("provider_order_id", name="uq_billing_payments_provider_order_id"),
        sa.UniqueConstraint("provider_payment_id", name="uq_billing_payments_provider_payment_id"),
    )
    op.create_index(op.f("ix_billing_payments_user_id"), "billing_payments", ["user_id"], unique=False)
    op.create_index(op.f("ix_billing_payments_subscription_id"), "billing_payments", ["subscription_id"], unique=False)
    op.create_index(op.f("ix_billing_payments_status"), "billing_payments", ["status"], unique=False)
    op.create_index("ix_billing_payments_user_created", "billing_payments", ["user_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_billing_payments_user_created", table_name="billing_payments")
    op.drop_index(op.f("ix_billing_payments_status"), table_name="billing_payments")
    op.drop_index(op.f("ix_billing_payments_subscription_id"), table_name="billing_payments")
    op.drop_index(op.f("ix_billing_payments_user_id"), table_name="billing_payments")
    op.drop_table("billing_payments")
    op.drop_column("subscriptions", "trial_used")
    op.drop_column("subscriptions", "trial_ends_at")
