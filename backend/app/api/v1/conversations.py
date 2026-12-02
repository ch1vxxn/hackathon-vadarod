import asyncio
from uuid import UUID

import httpx
from fastapi import APIRouter, Request, Response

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
) -> Message | Response:
    http: httpx.AsyncClient = request.app.state.bank_http
    chat: ChatModel | None = request.app.state.chat_model
    gateway = BankGateway(http, owner, request.headers.get("Authorization", ""))
    generation = conversations.send_message(session, id, owner, body, gateway, chat)
    if (
        body.channel != "WEB"
        or body.draftRef is not None
        or "text/event-stream" not in request.headers.get("Accept", "")
    ):
        return await generation

    async def wait_for_disconnect() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            continue

    job = asyncio.create_task(generation)
    disconnect = asyncio.create_task(wait_for_disconnect())
    try:
        done, _ = await asyncio.wait(
            (job, disconnect), return_when=asyncio.FIRST_COMPLETED
        )
        if job in done:
            return job.result()
        return Response(status_code=499)
    finally:
        # Keep the request's DB session open until cancellation has unwound
        # model I/O and rolled back any uncommitted conversation changes.
        for task in (job, disconnect):
            if not task.done():
                task.cancel()
        await asyncio.gather(job, disconnect, return_exceptions=True)
