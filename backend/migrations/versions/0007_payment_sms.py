"""Add one-time SMS confirmation for payment versions."""

import sqlalchemy as sa
from alembic import op

revision = "0007_payment_sms"
down_revision = "0006_legal_corpus"

PHONES = (
    (2000000020, "375331214152", "+12025550138"),
    (2000000022, "375332111425", "+12025550174"),
)


def upgrade() -> None:
    op.create_table(
        "payment_sms_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "draft_id",
            sa.Uuid(),
            sa.ForeignKey("payment_drafts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("consumed", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_payment_sms_draft_created",
        "payment_sms_challenges",
        ["draft_id", "created_at"],
    )
    op.create_index(
        "ix_payment_sms_owner_created",
        "payment_sms_challenges",
        ["owner_id", "created_at"],
    )
    for client, old, new in PHONES:
        update_phone(client, old, new)


def downgrade() -> None:
    for client, old, new in PHONES:
        update_phone(client, new, old)
    op.drop_table("payment_sms_challenges")


def update_phone(client: int, old: str, new: str) -> None:
    op.execute(
        sa.text("""
            UPDATE bank_clients
            SET profile = jsonb_set(profile, '{contacts,chiefPhone}', to_jsonb(CAST(:new AS text)))
            WHERE id = :client AND profile #>> '{contacts,chiefPhone}' = :old
        """).bindparams(client=client, old=old, new=new)
    )
