from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


class CreateConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clientMessageId: UUID
    text: str = Field(min_length=1)
    channel: Literal["WEB", "IOS"]
    inputMode: Literal["text", "voice"] = "text"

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
    kind: Literal["user_text", "clarification", "error"]
    text: str
    data: dict[str, JsonValue] = Field(default_factory=dict)
    actions: list[Literal["confirm", "cancel", "explain", "retry"]] = Field(
        default_factory=list
    )


class ConversationCreated(BaseModel):
    conversationId: UUID


class ConversationView(ConversationCreated):
    messages: list[Message]
    activeDraft: dict[str, JsonValue] | None = None
