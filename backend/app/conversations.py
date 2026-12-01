from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import capture
from app.bank_gateway import BankGateway
from app.chat_model import ChatModel
from app.chat_routing import route_chat
from app.conversation_schemas import (
    ConversationCreated,
    ConversationView,
    DraftDecision,
    Message,
    SendMessage,
)
from app.errors import ApiError
from app.explanations import latest_explanation, snapshot
from app.models import Client, Conversation, ConversationTurn, PaymentDecision
from app.payment_decisions import decide, previous_decision
from app.payment_workflow import active_draft, draft_view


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
    turns = list(
        await session.scalars(
            select(ConversationTurn)
            .where(ConversationTurn.conversation_id == conversation_id)
            .order_by(ConversationTurn.id)
        )
    )
    decisions = await session.scalars(
        select(PaymentDecision).where(
            PaymentDecision.conversation_id == conversation_id
        )
    )
    timeline = [
        (turn.created_at, [turn.user_message, turn.assistant_message]) for turn in turns
    ]
    timeline.extend(
        (
            decision.created_at,
            [decision.user_message, decision.response]
            if decision.user_message
            else [decision.response],
        )
        for decision in decisions
    )
    return ConversationView(
        conversationId=conversation_id,
        activeDraft=draft_view(draft) if draft else None,
        messages=[
            Message.model_validate(message)
            for _, messages in sorted(timeline, key=lambda entry: entry[0])
            for message in messages
        ],
    )


async def send_message(
    session: AsyncSession,
    conversation_id: UUID,
    owner_id: int,
    request: SendMessage,
    bank: BankGateway,
    chat: ChatModel | None,
) -> Message:
    command = request.text.casefold().strip().rstrip(".!").strip()
    if (
        request.inputMode == "text"
        and request.draftRef
        and command
        in {
            "да",
            "да, подтверждаю",
            "подтверждаю",
            "нет",
            "нет, отменяю",
        }
    ):
        return await decide(
            session,
            bank,
            owner_id,
            request.draftRef.draftId,
            DraftDecision(
                actionId=request.clientMessageId,
                version=request.draftRef.version,
                decision="cancel" if command.startswith("нет") else "confirm",
                channel=request.channel,
            ),
            conversation_id=conversation_id,
            reply=request,
        )
    body = request.model_dump(mode="json", exclude_none=True)
    async with session.begin():
        conversation = await owned_conversation(
            session, conversation_id, owner_id, for_update=True
        )
        if await previous_decision(
            session, conversation.id, "text", request.clientMessageId
        ):
            raise ApiError(
                409, "IDEMPOTENCY_CONFLICT", "Этот clientMessageId уже использован."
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
        with capture(session, owner_id, conversation_id, trace_id):
            if command.rstrip("?").strip() in {
                "почему",
                "почему ты так решил",
                "почему ты так решила",
            }:
                assistant = await latest_explanation(
                    session, owner_id, conversation_id, trace_id
                )
            elif command in {
                "да",
                "да, подтверждаю",
                "подтверждаю",
                "нет",
                "нет, отменяю",
            } and await active_draft(session, conversation):
                assistant = Message(
                    messageId=uuid4(),
                    traceId=trace_id,
                    role="assistant",
                    kind="clarification",
                    text="Откройте актуальную карточку и нажмите «Подтвердить» или «Отменить».",
                    data={"reason": "confirmation_context", "missing": []},
                )
            else:
                assistant = await route_chat(
                    session, conversation, bank, chat, request.text, trace_id
                )
            if assistant.kind not in {"assistant_text", "explanation"}:
                assistant.actions.append("explain")
            if (
                assistant.kind == "error"
                and assistant.data.get("code") == "BANK_READ_FAILED"
            ):
                assistant.actions.append("retry")
            snapshot(assistant)
        session.add(
            ConversationTurn(
                conversation_id=conversation_id,
                client_message_id=request.clientMessageId,
                trace_id=trace_id,
                created_at=datetime.now(UTC),
                request_body=body,
                user_message=user.model_dump(mode="json"),
                assistant_message=assistant.model_dump(mode="json"),
            )
        )
        return assistant
