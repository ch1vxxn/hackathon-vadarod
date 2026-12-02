import hmac
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.conversation_schemas import DraftDetails
from app.core import get_settings
from app.disbursements import REGISTER_ATTRIBUTE, payroll_paid
from app.errors import ApiError
from app.forecast_input import now_minsk
from app.models import (
    Account,
    BankWriteReceipt,
    Document,
    PaymentDecision,
    PaymentDraft,
)
from app.schemas import Attribute, DocumentStatus, DocumentView
from app.services import CURRENCIES, require_client

BankStep = Literal["create", "patch", "sign"]
STEPS: tuple[BankStep, ...] = ("create", "patch", "sign")
STATUS_NAMES = {
    17000: "Черновик",
    17010: "Готов к подписанию",
    17020: "Принят банком",
    17041: "Исполнен",
    17042: "Отклонён",
}


class CreatePayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    docType: Literal["PAYDOCBY"]
    serviceType: Literal["INTERNET_CLIENT", "MOBILE_CLIENT"]
    customerCreatorId: int


class PaymentCreated(BaseModel):
    id: int


class FillPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attributes: list[Attribute]


class SignPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signerId: int
    signType: Literal["OTP_SMS"]
    signature: str


def approval_signature(decision_id: UUID, step: BankStep, key: UUID) -> str:
    secret = get_settings().bank_jwt_secret.get_secret_value().encode()
    return hmac.digest(
        secret, f"bubi-bank-write:{decision_id}:{step}:{key}".encode(), "sha256"
    ).hex()


def step_payload(decision: PaymentDecision, step: BankStep) -> BaseModel:
    creator = int(decision.snapshot["creatorId"])
    if step == "create":
        return CreatePayment(
            docType="PAYDOCBY",
            customerCreatorId=creator,
            serviceType="INTERNET_CLIENT"
            if decision.channel == "WEB"
            else "MOBILE_CLIENT",
        )
    if step == "sign":
        return SignPayment(signerId=creator, signType="OTP_SMS", signature="000000")
    draft = DraftDetails.model_validate(decision.snapshot["details"])
    date = decision.created_at.astimezone(now_minsk().tzinfo).strftime("%d.%m.%Y")
    currency = next(
        code for code, label in CURRENCIES.items() if label == draft.currency
    )
    attributes = {
        "COMMON_COLUMNS_AMOUNT": f"{draft.amount:.2f}",
        "COMMON_COLUMNS_DOC_DATE": date,
        "COMMON_COLUMNS_DOC_NUMBER": str(decision.document_id),
        "COMMON_COLUMNS_CUSTOMER_UNP": str(decision.snapshot["payerUnp"]),
        "COMMON_COLUMNS_CUSTOMER_ACCOUNT": draft.payerAccount,
        "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE": currency,
        "COMMON_COLUMNS_CONTRAGENT": draft.recipientName,
        "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": draft.recipientUnp,
        "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": draft.recipientAccount,
        "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": draft.recipientBic,
        "CONTRAGENT_BANK_COUNTRY_CODE": "112",
        "PAYMENT_PURPOSE": draft.purpose,
        "PAYMENT_TYPE": "1",
        "PAYMENT_URGENCY": "21",
        "CHARGES_TYPE": "1",
    }
    if draft.payrollRegisterId is not None:
        attributes[REGISTER_ATTRIBUTE] = draft.payrollRegisterId
    return FillPayment(
        attributes=[Attribute(enumName=k, value=v) for k, v in attributes.items()]
    )


async def write_payment(
    session: AsyncSession,
    owner: int,
    client_id: int,
    decision_id: UUID,
    key: UUID,
    signature: str,
    step: BankStep,
    body: BaseModel,
    document_id: int | None = None,
    *,
    reject: bool = False,
) -> tuple[dict[str, object], bool]:
    if not hmac.compare_digest(approval_signature(decision_id, step, key), signature):
        raise ApiError(403, "APPROVAL_REQUIRED", "Требуется подтверждённое решение.")
    async with session.begin():
        await require_client(session, client_id, owner)
        decision = await session.get(PaymentDecision, decision_id)
        if (
            decision is None
            or decision.owner_id != owner
            or decision.decision != "confirm"
            or decision.keys.get(step) != str(key)
        ):
            raise ApiError(
                403, "APPROVAL_REQUIRED", "Требуется подтверждённое решение."
            )
        # Serialize simulator operations for this document independently of the
        # application transaction that records orchestration progress.
        await session.scalar(
            select(PaymentDraft.id)
            .where(PaymentDraft.id == decision.draft_id)
            .with_for_update()
        )
        if body.model_dump(mode="json") != step_payload(decision, step).model_dump(
            mode="json"
        ):
            raise ApiError(
                409, "APPROVAL_MISMATCH", "Реквизиты отличаются от подтверждённых."
            )
        receipt = await session.get(BankWriteReceipt, key)
        if receipt is not None:
            if document_id is not None and receipt.document_id != document_id:
                raise ApiError(
                    409, "DOCUMENT_MISMATCH", "Поручение не соответствует решению."
                )
            return dict(receipt.response), True

        if step == "create":
            assert isinstance(body, CreatePayment)
            number = await session.scalar(
                text("SELECT nextval('bubi_payment_document_id')")
            )
            view = DocumentView(
                id=number,
                docType=body.docType,
                status=DocumentStatus(id=17000, name=STATUS_NAMES[17000]),
                customerCreatorId=body.customerCreatorId,
                postClientCreatorId=int(decision.snapshot["creatorRole"]),
                serviceType=body.serviceType,
                isFavorite=False,
                attributes=[],
            )
            document = Document(
                id=number,
                client_id=owner,
                doc_type=view.docType,
                status_id=view.status.id,
                is_favorite=False,
                doc_date=decision.created_at.astimezone(now_minsk().tzinfo).date(),
                executed_at=None,
                amount=Decimal("0.00"),
                payload=view.model_dump(mode="json"),
            )
            session.add(document)
            result: dict[str, object] = {"id": number}
        else:
            existing = await session.get(Document, document_id, with_for_update=True)
            if (
                existing is None
                or existing.client_id != owner
                or existing.id != decision.document_id
            ):
                raise ApiError(404, "DOCUMENT_NOT_FOUND", "Поручение недоступно.")
            document = existing
            view = DocumentView.model_validate(document.payload)
            if isinstance(body, FillPayment) and document.status_id == 17000:
                view.attributes = body.attributes
                details = view.requisites()
                document.amount = details.amount
                document.doc_date = details.doc_date
                status = 17010
            elif step == "sign" and document.status_id == 17010:
                status = await _sign(
                    session, owner, document, view, now_minsk(), reject, decision
                )
            else:
                raise ApiError(
                    409, "INVALID_BANK_STATUS", "Поручение ещё не готово к этому шагу."
                )
            document.status_id = status
            view.status = DocumentStatus(id=status, name=STATUS_NAMES[status])
            document.payload = view.model_dump(mode="json")
            result = document.payload
        session.add(
            BankWriteReceipt(
                key=key,
                decision_id=decision.id,
                step=step,
                document_id=document.id,
                response=result,
            )
        )
        return result, False


async def _sign(
    session: AsyncSession,
    owner: int,
    document: Document,
    view: DocumentView,
    now: datetime,
    reject: bool,
    decision: PaymentDecision,
) -> int:
    details = view.requisites()
    if reject:
        return 17042
    card = DraftDetails.model_validate(decision.snapshot["details"])
    credits: dict[str, Decimal] = {
        iban: Decimal(amount)
        for iban, amount in decision.snapshot.get("credits", {}).items()
    }
    if card.operation != "supplier" and (
        details.payer_account in credits
        or not credits
        or any(amount <= 0 for amount in credits.values())
        or sum(credits.values()) != details.amount
    ):
        return 17042
    # Hold the payer and all destination locks until both balances and the
    # idempotency receipt are committed by write_payment.
    accounts = {
        account.iban: account
        for account in await session.scalars(
            select(Account)
            .where(
                Account.client_id == owner,
                Account.iban.in_({details.payer_account, *credits}),
            )
            .order_by(Account.iban)
            .with_for_update()
        )
    }
    if len(accounts) != 1 + len(credits) or any(
        account.balance is None or account.currency_code != details.currency_code
        for account in accounts.values()
    ):
        return 17042
    account = accounts[details.payer_account]
    assert account.balance is not None
    if not 0 < details.amount <= account.balance:
        return 17042
    if card.payrollRegisterId is not None and await payroll_paid(
        session, owner, card.payrollRegisterId, list(credits)
    ):
        return 17042
    for iban, amount in credits.items():
        balance = accounts[iban].balance
        assert balance is not None
        if balance + amount >= Decimal(10**13):
            return 17042
    account.balance -= details.amount
    for iban, amount in credits.items():
        target = accounts[iban]
        assert target.balance is not None
        target.balance += amount
    document.executed_at = now
    view.attributes.extend(
        Attribute(enumName=name, value=now.strftime("%d.%m.%Y %H:%M:%S"))
        for name in ("COMMON_COLUMNS_DATE_RECEIVED", "COMMON_COLUMNS_DATE_EXECUTION")
    )
    return 17041
