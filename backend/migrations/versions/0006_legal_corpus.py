"""Store immutable legal index versions and the active version pointer."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_legal_corpus"
down_revision = "0005_payment_decisions"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("legal_context", JSONB()))
    op.create_table(
        "legal_corpus_versions",
        sa.Column("version", sa.String(64), primary_key=True),
    )
    op.create_table(
        "legal_corpus_active",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "version",
            sa.String(64),
            sa.ForeignKey("legal_corpus_versions.version"),
            nullable=False,
        ),
        sa.CheckConstraint("id = 1"),
    )
    op.create_table(
        "legal_fragments",
        sa.Column(
            "version",
            sa.String(64),
            sa.ForeignKey("legal_corpus_versions.version", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("source_id", sa.String(), primary_key=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
    )
    op.execute(
        "CREATE INDEX ix_legal_fragments_fts ON legal_fragments "
        "USING gin (to_tsvector('russian', search_text))"
    )


def downgrade() -> None:
    op.drop_table("legal_fragments")
    op.drop_table("legal_corpus_active")
    op.drop_table("legal_corpus_versions")
    op.drop_column("conversations", "legal_context")
