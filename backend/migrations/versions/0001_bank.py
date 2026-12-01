"""Create the banking simulator schema."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_bank"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "bank_clients",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("profile", JSONB(), nullable=False),
    )
    op.create_table(
        "bank_accounts",
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("bank_clients.id"),
            primary_key=True,
        ),
        sa.Column("iban", sa.String(28), primary_key=True),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column("balance", sa.Numeric(15, 2)),
    )
    op.create_index("ix_bank_accounts_iban", "bank_accounts", ["iban"])
    op.create_table(
        "bank_counterparties",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("account", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("unp", sa.String(), nullable=False),
        sa.Column("profile", JSONB(), nullable=False),
    )
    op.create_table(
        "bank_client_counterparties",
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("bank_clients.id"),
            primary_key=True,
        ),
        sa.Column("counterparty_id", sa.String(), primary_key=True),
    )
    op.create_table(
        "bank_documents",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("bank_clients.id"),
            nullable=False,
        ),
        sa.Column("doc_type", sa.String(), nullable=False),
        sa.Column("status_id", sa.Integer(), nullable=False),
        sa.Column("is_favorite", sa.Boolean(), nullable=False),
        sa.Column("doc_date", sa.Date(), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True)),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
    )
    op.create_index(
        "ix_bank_documents_client_date", "bank_documents", ["client_id", "doc_date"]
    )


def downgrade() -> None:
    op.drop_table("bank_documents")
    op.drop_table("bank_client_counterparties")
    op.drop_table("bank_counterparties")
    op.drop_table("bank_accounts")
    op.drop_table("bank_clients")
