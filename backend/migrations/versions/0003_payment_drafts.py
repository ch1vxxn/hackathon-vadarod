"""Persist local payment drafts and ongoing payment requests."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_payment_drafts"
down_revision = "0002_conversations"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("payment_context", JSONB()))
    op.create_table(
        "payment_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
    )
    op.create_index(
        "ix_payment_drafts_conversation_id", "payment_drafts", ["conversation_id"]
    )


def downgrade() -> None:
    op.drop_table("payment_drafts")
    op.drop_column("conversations", "payment_context")
