from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from app.payment_input import CurrencyCode


class CreateConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draftId: UUID
    version: int = Field(ge=1)


class DraftDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actionId: UUID
    version: int = Field(ge=1)
    decision: Literal["confirm", "cancel"]
    channel: Literal["WEB", "IOS"]
    challengeId: UUID | None = None
    code: str | None = Field(
        default=None, pattern=r"^[0-9]{6}$", exclude=True, repr=False
    )


class SmsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clientMessageId: UUID
    text: str = Field(min_length=1)
    channel: Literal["WEB", "IOS"]
    inputMode: Literal["text", "voice"] = "text"
    draftRef: DraftRef | None = None

    @field_validator("text")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Укажите текст сообщения.")
        return value


class Message(BaseModel):
    messageId: UUID
    traceId: UUID
    role: Literal["user", "assistant"]
    kind: Literal[
        "user_text",
        "assistant_text",
        "clarification",
        "search_result",
        "draft",
        "forecast",
        "payment_status",
        "explanation",
        "legal_answer",
        "error",
    ]
    text: str
    data: dict[str, JsonValue] = Field(default_factory=dict)
    actions: list[Literal["confirm", "cancel", "explain", "retry"]] = Field(
        default_factory=list
    )


class ConversationCreated(BaseModel):
    conversationId: UUID


class DraftDetails(BaseModel):
    amount: Decimal
    currency: CurrencyCode
    payerAccount: str
    recipientName: str
    recipientAccount: str
    recipientUnp: str
    recipientBic: str
    purpose: str
    sourceDocumentId: int | None = None
    operation: Literal["supplier", "personal", "payroll", "tax"] = "supplier"
    payrollRegisterId: str | None = None
    availableBalance: Decimal
    commission: None = None
    simulation: Literal[True] = True


class DraftView(DraftDetails):
    draftId: UUID
    version: int
    status: Literal[
        "pending_confirmation",
        "superseded",
        "processing",
        "executed",
        "accepted",
        "rejected",
        "cancelled",
    ] = "pending_confirmation"


class ConversationView(ConversationCreated):
    messages: list[Message]
    activeDraft: DraftView | None = None
