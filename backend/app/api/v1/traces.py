from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import Owner, Session
from app.conversation_schemas import Message
from app.explanations import explain

router = APIRouter(prefix="/bubi/v1/traces", tags=["Explanations"])


@router.get("/{id}/explanation", response_model=Message)
async def explanation(id: UUID, session: Session, owner: Owner) -> Message:
    return await explain(session, owner, id)
