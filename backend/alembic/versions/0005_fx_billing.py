"""fx conversion fields on billing_payments

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16 18:55:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("billing_payments", sa.Column("charge_currency", sa.String(length=3), nullable=False,
                                                 server_default="USD"))
    op.add_column("billing_payments", sa.Column("amount_charged", sa.Numeric(precision=12, scale=2), nullable=False,
                                                 server_default="0"))
    op.add_column("billing_payments", sa.Column("fx_rate_usd_to_inr", sa.Numeric(precision=10, scale=4),
                                                 nullable=False, server_default="1"))
    op.execute("UPDATE billing_payments SET charge_currency = currency, amount_charged = amount_usd")


def downgrade() -> None:
    op.drop_column("billing_payments", "fx_rate_usd_to_inr")
    op.drop_column("billing_payments", "amount_charged")
    op.drop_column("billing_payments", "charge_currency")
