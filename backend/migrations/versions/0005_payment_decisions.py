"""Persist payment approvals, bank receipts and audit events."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_payment_decisions"
down_revision = "0004_forecast_context"


def upgrade() -> None:
    op.execute("CREATE SEQUENCE bubi_payment_document_id AS bigint START WITH 20096001")
    op.create_table(
        "payment_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "draft_id",
            sa.Uuid(),
            sa.ForeignKey("payment_drafts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("channel", sa.String(), nullable=False),
        sa.Column("trace_id", sa.Uuid(), unique=True, nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_body", JSONB(), nullable=False),
        sa.Column("user_message", JSONB()),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column("keys", JSONB(), nullable=False),
        sa.Column("document_id", sa.BigInteger()),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("conversation_id", "origin", "action_id"),
        sa.UniqueConstraint("draft_id", "version"),
    )
    op.create_index(
        "ix_payment_decisions_history",
        "payment_decisions",
        ["conversation_id", "created_at"],
    )
    op.create_table(
        "bank_write_receipts",
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column(
            "decision_id",
            sa.Uuid(),
            sa.ForeignKey("payment_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step", sa.String(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
    )
    op.create_table(
        "trace_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trace_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.String(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("facts", JSONB(), nullable=False),
    )
    op.create_index("ix_trace_events_trace", "trace_events", ["trace_id", "id"])


def downgrade() -> None:
    op.drop_table("trace_events")
    op.drop_table("bank_write_receipts")
    op.drop_table("payment_decisions")
    op.execute("DROP SEQUENCE bubi_payment_document_id")
