from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from pydantic import BaseModel

from app import services
from app.api.dependencies import BankSession, Owner
from app.bank_payments import (
    BankStep,
    CreatePayment,
    FillPayment,
    PaymentCreated,
    SignPayment,
    write_payment,
)
from app.core import get_settings
from app.errors import ApiError
from app.schemas import (
    BalanceView,
    ClientProfile,
    CounterpartyView,
    DocumentFilters,
    DocumentView,
)

router = APIRouter(prefix="/api/v1", tags=["Bank simulator"])


async def request_id(
    response: Response, value: Annotated[UUID, Header(alias="X-Request-ID")]
) -> None:
    response.headers["X-Request-ID"] = str(value)


ClientID = Annotated[int, Path(gt=0, le=2**63 - 1)]


@router.get(
    "/clients/{id}", response_model=ClientProfile, dependencies=[Depends(request_id)]
)
async def client(id: ClientID, session: BankSession, owner: Owner) -> ClientProfile:
    return await services.get_profile(session, id, owner)


@router.get(
    "/clients/{id}/counterparties",
    response_model=list[CounterpartyView],
    dependencies=[Depends(request_id)],
)
async def counterparties(
    id: ClientID,
    session: BankSession,
    owner: Owner,
    unp: Annotated[str | None, Query(pattern=r"^[0-9]{9}$")] = None,
    name: Annotated[str | None, Query(min_length=1)] = None,
) -> list[CounterpartyView]:
    return await services.get_counterparties(session, id, owner, unp, name)


@router.get(
    "/clients/{id}/documents",
    response_model=list[DocumentView],
    dependencies=[Depends(request_id)],
)
async def documents(
    id: ClientID,
    session: BankSession,
    owner: Owner,
    filters: Annotated[DocumentFilters, Query()],
) -> list[DocumentView]:
    if get_settings().bubi_demo_fault == "documents_500":
        raise ApiError(
            500, "DEMO_BANK_FAILURE", "История платежей временно недоступна."
        )
    return await services.get_documents(session, id, owner, filters)


@router.get(
    "/accounts/{accountNumber}/balance",
    response_model=BalanceView,
    dependencies=[Depends(request_id)],
)
async def balance(
    accountNumber: str, session: BankSession, owner: Owner
) -> BalanceView:
    return await services.get_balance(session, accountNumber, owner)


class Approval(BaseModel):
    decision_id: UUID
    key: UUID
    signature: str


async def write_approval(
    decision_id: Annotated[UUID | None, Header(alias="X-Bubi-Decision")] = None,
    key: Annotated[UUID | None, Header(alias="X-Idempotency-Key")] = None,
    signature: Annotated[str, Header(alias="X-Bubi-Approval")] = "",
) -> Approval:
    if decision_id is None or key is None or not signature:
        raise ApiError(403, "APPROVAL_REQUIRED", "Требуется подтверждённое решение.")
    return Approval(decision_id=decision_id, key=key, signature=signature)


Approved = Annotated[Approval, Depends(write_approval)]
DocumentID = Annotated[int, Path(gt=0, le=2**63 - 1)]


async def _write(
    session: BankSession,
    owner: Owner,
    client_id: int,
    approval: Approval,
    step: BankStep,
    body: BaseModel,
    document_id: int | None = None,
) -> dict[str, object]:
    fault = get_settings().bubi_demo_fault
    result, replay = await write_payment(
        session,
        owner,
        client_id,
        approval.decision_id,
        approval.key,
        approval.signature,
        step,
        body,
        document_id,
        reject=fault == "reject_sign",
    )
    if not replay and fault == f"drop_{step}":
        raise ApiError(
            503, "DEMO_LOST_RESPONSE", "Ответ симулятора временно недоступен."
        )
    return result


@router.post(
    "/clients/{id}/documents",
    status_code=201,
    response_model=PaymentCreated,
    dependencies=[Depends(request_id)],
)
async def create_payment(
    id: ClientID,
    body: CreatePayment,
    session: BankSession,
    owner: Owner,
    approval: Approved,
    response: Response,
) -> PaymentCreated:
    result = PaymentCreated.model_validate(
        await _write(session, owner, id, approval, "create", body)
    )
    response.headers["Location"] = f"/api/v1/clients/{id}/documents/{result.id}"
    return result


@router.patch(
    "/clients/{id}/documents/{documentId}",
    response_model=DocumentView,
    dependencies=[Depends(request_id)],
)
async def patch_payment(
    id: ClientID,
    documentId: DocumentID,
    body: FillPayment,
    session: BankSession,
    owner: Owner,
    approval: Approved,
) -> DocumentView:
    return DocumentView.model_validate(
        await _write(session, owner, id, approval, "patch", body, documentId)
    )


@router.post(
    "/clients/{id}/documents/{documentId}/sign",
    response_model=DocumentView,
    dependencies=[Depends(request_id)],
)
async def sign_payment(
    id: ClientID,
    documentId: DocumentID,
    body: SignPayment,
    session: BankSession,
    owner: Owner,
    approval: Approved,
) -> DocumentView:
    return DocumentView.model_validate(
        await _write(session, owner, id, approval, "sign", body, documentId)
    )
