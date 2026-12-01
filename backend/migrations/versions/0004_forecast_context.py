"""Persist forecast inputs and their scope within a conversation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_forecast_context"
down_revision = "0003_payment_drafts"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("forecast_context", JSONB()))


def downgrade() -> None:
    op.drop_column("conversations", "forecast_context")
