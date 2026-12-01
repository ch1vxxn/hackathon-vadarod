from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.conversation_schemas import (
    ConversationCreated,
    ConversationView,
    Message,
    SendMessage,
)
from app.errors import ApiError
from app.models import Client, Conversation, ConversationTurn


async def create_conversation(
    session: AsyncSession, owner_id: int
) -> ConversationCreated:
    conversation_id = uuid4()
    async with session.begin():
        if await session.get(Client, owner_id) is None:
            raise ApiError(401, "UNAUTHORIZED", "Восстановите демо-сессию.")
        session.add(Conversation(id=conversation_id, owner_id=owner_id))
    return ConversationCreated(conversationId=conversation_id)


async def owned_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    owner_id: int,
    *,
    for_update: bool = False,
) -> None:
    query = select(Conversation.id).where(
        Conversation.id == conversation_id, Conversation.owner_id == owner_id
    )
    if for_update:
        query = query.with_for_update()
    if await session.scalar(query) is None:
        raise ApiError(404, "CONVERSATION_NOT_FOUND", "Диалог недоступен.")


async def read_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    owner_id: int,
) -> ConversationView:
    await owned_conversation(session, conversation_id, owner_id)
    turns = await session.scalars(
        select(ConversationTurn)
        .where(ConversationTurn.conversation_id == conversation_id)
        .order_by(ConversationTurn.id)
    )
    return ConversationView(
        conversationId=conversation_id,
        messages=[
            Message.model_validate(message)
            for turn in turns
            for message in (turn.user_message, turn.assistant_message)
        ],
    )


async def send_message(
    session: AsyncSession,
    conversation_id: UUID,
    owner_id: int,
    request: SendMessage,
) -> Message:
    body = request.model_dump(mode="json")
    async with session.begin():
        await owned_conversation(session, conversation_id, owner_id, for_update=True)
        stored = await session.scalar(
            select(ConversationTurn).where(
                ConversationTurn.conversation_id == conversation_id,
                ConversationTurn.client_message_id == request.clientMessageId,
            )
        )
        if stored is not None:
            if stored.request_body != body:
                raise ApiError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "Этот clientMessageId уже использован с другими параметрами.",
                )
            return Message.model_validate(stored.assistant_message)

        trace_id = uuid4()
        user = Message(
            messageId=uuid4(),
            traceId=trace_id,
            role="user",
            kind="user_text",
            text=request.text,
        )
        assistant = Message(
            messageId=uuid4(),
            traceId=trace_id,
            role="assistant",
            kind="clarification",
            text="Уточните, какую операцию вы хотите выполнить.",
            data={"missing": ["intent"]},
        )
        session.add(
            ConversationTurn(
                conversation_id=conversation_id,
                client_message_id=request.clientMessageId,
                trace_id=trace_id,
                request_body=body,
                user_message=user.model_dump(mode="json"),
                assistant_message=assistant.model_dump(mode="json"),
            )
        )
        return assistant
