from uuid import UUID

import httpx
from fastapi import APIRouter, Request

from app import conversations
from app.api.dependencies import Owner, Session
from app.bank_gateway import BankGateway
from app.chat_model import ChatModel
from app.conversation_schemas import (
    ConversationCreated,
    ConversationView,
    CreateConversation,
    Message,
    SendMessage,
)

router = APIRouter(prefix="/bubi/v1/conversations", tags=["Conversations"])


@router.post("", status_code=201, response_model=ConversationCreated)
async def create(
    body: CreateConversation, session: Session, owner: Owner
) -> ConversationCreated:
    return await conversations.create_conversation(session, owner)


@router.get("/{id}", response_model=ConversationView)
async def read(id: UUID, session: Session, owner: Owner) -> ConversationView:
    return await conversations.read_conversation(session, id, owner)


@router.post("/{id}/messages", response_model=Message)
async def send(
    id: UUID,
    body: SendMessage,
    session: Session,
    owner: Owner,
    request: Request,
) -> Message:
    http: httpx.AsyncClient = request.app.state.bank_http
    chat: ChatModel | None = request.app.state.chat_model
    gateway = BankGateway(http, owner, request.headers.get("Authorization", ""))
    return await conversations.send_message(session, id, owner, body, gateway, chat)
