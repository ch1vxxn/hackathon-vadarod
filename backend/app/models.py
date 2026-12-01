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
