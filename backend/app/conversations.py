from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank_gateway import BankGateway
from app.conversation_schemas import (
    ConversationCreated,
    ConversationView,
    Message,
    SendMessage,
)
from app.errors import ApiError
from app.forecast import forecast_reply
from app.models import Client, Conversation, ConversationTurn
from app.payment_workflow import active_draft, draft_view, payment_reply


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
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.owner_id == owner_id
    )
    conversation = await session.scalar(query.with_for_update(read=not for_update))
    if conversation is None:
        raise ApiError(404, "CONVERSATION_NOT_FOUND", "Диалог недоступен.")
    return conversation


async def read_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    owner_id: int,
) -> ConversationView:
    conversation = await owned_conversation(session, conversation_id, owner_id)
    draft = await active_draft(session, conversation)
    turns = await session.scalars(
        select(ConversationTurn)
        .where(ConversationTurn.conversation_id == conversation_id)
        .order_by(ConversationTurn.id)
    )
    return ConversationView(
        conversationId=conversation_id,
        activeDraft=draft_view(draft) if draft else None,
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
    bank: BankGateway,
) -> Message:
    body = request.model_dump(mode="json")
    async with session.begin():
        conversation = await owned_conversation(
            session, conversation_id, owner_id, for_update=True
        )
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
        assistant = await forecast_reply(
            session, conversation, bank, request.text, trace_id
        )
        if assistant is None:
            assistant = await payment_reply(
                session, conversation, bank, request.text, trace_id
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
