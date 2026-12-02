from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Client(Base):
    __tablename__ = "bank_clients"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Account(Base):
    __tablename__ = "bank_accounts"

    client_id: Mapped[int] = mapped_column(ForeignKey(Client.id), primary_key=True)
    iban: Mapped[str] = mapped_column(String(28), primary_key=True, index=True)
    currency_code: Mapped[str] = mapped_column(String(3))
    balance: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))


class Counterparty(Base):
    __tablename__ = "bank_counterparties"

    id: Mapped[str] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    unp: Mapped[str]
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ClientCounterparty(Base):
    __tablename__ = "bank_client_counterparties"

    client_id: Mapped[int] = mapped_column(ForeignKey(Client.id), primary_key=True)
    # Some fixture links reference an ID absent from the counterparty directory.
    counterparty_id: Mapped[str] = mapped_column(primary_key=True)


class Document(Base):
    __tablename__ = "bank_documents"
    __table_args__ = (Index("ix_bank_documents_client_date", "client_id", "doc_date"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey(Client.id))
    doc_type: Mapped[str]
    status_id: Mapped[int]
    is_favorite: Mapped[bool]
    doc_date: Mapped[date]
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    payment_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    forecast_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    legal_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "client_message_id"),
        Index("ix_conversation_turns_history", "conversation_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey(Conversation.id, ondelete="CASCADE")
    )
    client_message_id: Mapped[UUID]
    trace_id: Mapped[UUID] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    request_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    user_message: Mapped[dict[str, Any]] = mapped_column(JSONB)
    assistant_message: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PaymentDraft(Base):
    __tablename__ = "payment_drafts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey(Conversation.id, ondelete="CASCADE"),
        index=True,
    )
    owner_id: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int]
    status: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PaymentSmsChallenge(Base):
    __tablename__ = "payment_sms_challenges"
    __table_args__ = (
        Index("ix_payment_sms_draft_created", "draft_id", "created_at"),
        Index("ix_payment_sms_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    draft_id: Mapped[UUID] = mapped_column(
        ForeignKey(PaymentDraft.id, ondelete="CASCADE")
    )
    owner_id: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int]
    fingerprint: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int]
    consumed: Mapped[bool]


class PaymentDecision(Base):
    __tablename__ = "payment_decisions"
    __table_args__ = (
        UniqueConstraint("conversation_id", "origin", "action_id"),
        UniqueConstraint("draft_id", "version"),
        Index("ix_payment_decisions_history", "conversation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey(Conversation.id, ondelete="CASCADE")
    )
    draft_id: Mapped[UUID] = mapped_column(
        ForeignKey(PaymentDraft.id, ondelete="CASCADE")
    )
    version: Mapped[int]
    owner_id: Mapped[int] = mapped_column(BigInteger)
    action_id: Mapped[UUID]
    origin: Mapped[str]
    decision: Mapped[str]
    channel: Mapped[str]
    trace_id: Mapped[UUID] = mapped_column(unique=True)
    message_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    request_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    user_message: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    keys: Mapped[dict[str, Any]] = mapped_column(JSONB)
    document_id: Mapped[int | None] = mapped_column(BigInteger)
    stage: Mapped[int]
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    complete: Mapped[bool]


class BankWriteReceipt(Base):
    __tablename__ = "bank_write_receipts"

    key: Mapped[UUID] = mapped_column(primary_key=True)
    decision_id: Mapped[UUID] = mapped_column(
        ForeignKey(PaymentDecision.id, ondelete="CASCADE")
    )
    step: Mapped[str]
    document_id: Mapped[int] = mapped_column(BigInteger)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)


class TraceEvent(Base):
    __tablename__ = "trace_events"
    __table_args__ = (Index("ix_trace_events_trace", "trace_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trace_id: Mapped[UUID]
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey(Conversation.id, ondelete="CASCADE")
    )
    owner_id: Mapped[int] = mapped_column(BigInteger)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    request_id: Mapped[UUID]
    step: Mapped[str]
    outcome: Mapped[str]
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
