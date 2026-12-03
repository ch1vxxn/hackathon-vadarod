from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import httpx
from pydantic import JsonValue, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import event
from app.bank_gateway import BankGateway
from app.bank_payments import STEPS, PaymentCreated, approval_signature, step_payload
from app.conversation_schemas import DraftDecision, Message, SendMessage
from app.disbursements import (
    demo_configuration,
    payroll_paid,
    payroll_purpose,
    payroll_recipients,
)
from app.errors import ApiError
from app.models import (
    Account,
    Client,
    Conversation,
    ConversationTurn,
    Document,
    PaymentDecision,
    PaymentDraft,
)
from app.payment_sms import verify_challenge
from app.payment_workflow import PENDING, active_draft, draft_view
from app.schemas import DocumentView
from app.services import CURRENCIES, get_counterparties

Origin = Literal["button", "text"]


def _status(
    row: PaymentDecision,
    status: str,
    message: str,
    *,
    retry: bool = False,
) -> Message:
    return Message(
        messageId=row.message_id,
        traceId=row.trace_id,
        role="assistant",
        kind="payment_status",
        text=message,
        data={
            "draftId": str(row.draft_id),
            "version": row.version,
            "documentId": row.document_id,
            "status": status,
        },
        actions=["explain", "retry"] if retry else ["explain"],
    )


async def previous_decision(
    session: AsyncSession,
    conversation: UUID,
    origin: Origin,
    action_id: UUID,
) -> PaymentDecision | None:
    return (
        await session.scalars(
            select(PaymentDecision).where(
                PaymentDecision.conversation_id == conversation,
                PaymentDecision.origin == origin,
                PaymentDecision.action_id == action_id,
            )
        )
    ).one_or_none()


async def lock_draft(
    session: AsyncSession,
    owner: int,
    draft_id: UUID,
    conversation_id: UUID | None = None,
) -> tuple[Conversation, PaymentDraft]:
    candidate = await session.get(PaymentDraft, draft_id)
    if (
        candidate is None
        or candidate.owner_id != owner
        or (
            conversation_id is not None and candidate.conversation_id != conversation_id
        )
    ):
        raise ApiError(404, "DRAFT_NOT_FOUND", "Черновик недоступен.")
    conversation = await session.scalar(
        select(Conversation)
        .where(
            Conversation.id == candidate.conversation_id,
            Conversation.owner_id == owner,
        )
        .with_for_update()
    )
    if conversation is None:
        raise ApiError(404, "DRAFT_NOT_FOUND", "Черновик недоступен.")
    draft = await session.get(PaymentDraft, draft_id, populate_existing=True)
    assert draft is not None
    return conversation, draft


async def require_pending(
    session: AsyncSession, conversation: Conversation, draft: PaymentDraft, version: int
) -> None:
    if draft.version != version or draft.status != PENDING:
        current = (await active_draft(session, conversation)) or draft
        raise ApiError(
            409,
            "STALE_VERSION",
            "Карточка обновилась. Проверьте её состояние.",
            data={"currentDraft": draft_view(current).model_dump(mode="json")},
        )


async def decide(
    session: AsyncSession,
    bank: BankGateway,
    owner: int,
    draft_id: UUID,
    request: DraftDecision,
    *,
    conversation_id: UUID | None = None,
    reply: SendMessage | None = None,
) -> Message:
    origin: Origin = "text" if reply else "button"
    body = (reply or request).model_dump(
        mode="json", exclude_none=True, exclude={"challengeId", "code"}
    )
    rejected: ApiError | None = None
    decision_id: UUID | None = None
    async with session.begin():
        conversation, draft = await lock_draft(
            session, owner, draft_id, conversation_id
        )
        try:
            row = await _find_or_record(
                session,
                conversation,
                draft,
                request,
                origin,
                body,
                reply,
            )
            decision_id = row.id
        except ApiError as error:
            error.trace_id = uuid4()
            rejected = error
            event(
                session,
                owner,
                conversation.id,
                error.trace_id,
                "payment.validation",
                "rejected",
                code=error.code,
                draftId=str(draft.id),
                draftVersion=request.version,
                currentVersion=draft.version,
            )
    if rejected:
        raise rejected
    assert decision_id is not None
    return await _execute(session, bank, decision_id)


async def _find_or_record(
    session: AsyncSession,
    conversation: Conversation,
    draft: PaymentDraft,
    request: DraftDecision,
    origin: Origin,
    body: dict[str, JsonValue],
    reply: SendMessage | None,
) -> PaymentDecision:
    row = await previous_decision(session, conversation.id, origin, request.actionId)
    if row is not None:
        if row.request_body != body or row.draft_id != draft.id:
            raise ApiError(
                409, "IDEMPOTENCY_CONFLICT", "Этот ID решения уже использован."
            )
        return row
    if (
        reply is not None
        and await session.scalar(
            select(ConversationTurn.id).where(
                ConversationTurn.conversation_id == conversation.id,
                ConversationTurn.client_message_id == reply.clientMessageId,
            )
        )
        is not None
    ):
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT", "Этот clientMessageId уже использован."
        )
    await require_pending(session, conversation, draft, request.version)
    challenge = None
    if request.decision == "confirm":
        challenge = await verify_challenge(
            session, draft, request.challengeId, request.code
        )
    decision = await _record(session, conversation, draft, request, origin, body, reply)
    if challenge is not None:
        challenge.consumed = True
    return decision


async def _record(
    session: AsyncSession,
    conversation: Conversation,
    draft: PaymentDraft,
    request: DraftDecision,
    origin: Origin,
    body: dict[str, JsonValue],
    reply: SendMessage | None,
) -> PaymentDecision:
    card = draft_view(draft)
    snapshot: dict[str, JsonValue] = {"details": draft.details}
    if request.decision == "confirm":
        account = await session.get(
            Account, (draft.owner_id, card.payerAccount), with_for_update=True
        )
        if (
            account is None
            or account.balance is None
            or CURRENCIES.get(account.currency_code) != card.currency
            or not 0 < card.amount <= account.balance
        ):
            raise ApiError(
                409,
                "INSUFFICIENT_FUNDS",
                "Остатка на счёте недостаточно для этого поручения.",
            )
        client = await session.get(Client, draft.owner_id)
        if client is None:
            raise ApiError(
                409, "PAYMENT_SOURCE_UNAVAILABLE", "Подготовьте черновик заново."
            )
        snapshot.update(
            payerUnp=client.profile["unp"], balance=f"{account.balance:.2f}"
        )
        if card.operation == "supplier" and card.sourceDocumentId is None:
            config = demo_configuration(client)
            recipients = await get_counterparties(
                session, draft.owner_id, draft.owner_id, card.recipientUnp, None
            )
            if (
                config is None
                or card.payerAccount in config.accounts
                or not any(
                    row.account == card.recipientAccount
                    and row.bic == card.recipientBic
                    and row.name == card.recipientName
                    for row in recipients
                )
            ):
                raise ApiError(
                    409,
                    "INVALID_RECIPIENT",
                    "Проверьте реквизиты и подготовьте черновик заново.",
                )
            snapshot.update(creatorId=config.signer_id, creatorRole=draft.owner_id)
        elif card.operation == "supplier":
            source = (
                await session.get(Document, card.sourceDocumentId)
                if card.sourceDocumentId is not None
                else None
            )
            if source is None or source.client_id != draft.owner_id:
                raise ApiError(
                    409, "PAYMENT_SOURCE_UNAVAILABLE", "Подготовьте черновик заново."
                )
            source_view = DocumentView.model_validate(source.payload)
            snapshot.update(
                creatorId=source_view.customerCreatorId,
                creatorRole=source_view.postClientCreatorId,
            )
        else:
            config = demo_configuration(client)
            if config is None or card.payerAccount in config.accounts:
                raise ApiError(409, "INVALID_RECIPIENT", "Подготовьте черновик заново.")
            credits: dict[str, JsonValue]
            if card.operation == "personal":
                if card.recipientAccount != config.personal.iban:
                    raise ApiError(409, "INVALID_RECIPIENT", "Личный счёт изменился.")
                credits = {config.personal.iban: str(card.amount)}
            elif card.operation == "tax":
                tax = config.tax
                if (
                    tax is None
                    or card.recipientAccount != tax.iban
                    or card.recipientUnp != tax.unp
                    or card.recipientBic != tax.bic
                    or card.purpose != tax.purpose
                ):
                    raise ApiError(
                        409,
                        "TAX_DETAILS_CHANGED",
                        "Бюджетные реквизиты изменились. Подготовьте новый черновик.",
                    )
                credits = {tax.iban: str(card.amount)}
            else:
                register = card.payrollRegisterId or ""
                employees = payroll_recipients(config, register)
                credits = {row.iban: str(row.amount) for row in employees}
                if (
                    not employees
                    or card.recipientAccount != config.payroll_iban
                    or card.purpose != payroll_purpose(config, employees)
                    or len(credits) != len(employees)
                    or card.amount != sum(row.amount for row in employees)
                ):
                    raise ApiError(
                        409, "PAYROLL_CHANGED", "Зарплатная ведомость изменилась."
                    )
                if await payroll_paid(session, draft.owner_id, register, list(credits)):
                    raise ApiError(
                        409, "PAYROLL_ALREADY_PAID", "Эта ведомость уже выплачена."
                    )
            snapshot.update(
                creatorId=config.signer_id, creatorRole=draft.owner_id, credits=credits
            )
    trace = uuid4()
    row = PaymentDecision(
        id=uuid4(),
        conversation_id=conversation.id,
        draft_id=draft.id,
        version=draft.version,
        owner_id=draft.owner_id,
        action_id=request.actionId,
        origin=origin,
        decision=request.decision,
        channel=request.channel,
        trace_id=trace,
        message_id=uuid4(),
        created_at=datetime.now(UTC),
        request_body=body,
        user_message=Message(
            messageId=uuid4(),
            traceId=trace,
            role="user",
            kind="user_text",
            text=reply.text,
        ).model_dump(mode="json")
        if reply
        else None,
        snapshot=snapshot,
        keys={step: str(uuid4()) for step in STEPS},
        document_id=None,
        stage=0,
        complete=request.decision == "cancel",
    )
    draft.status = "cancelled" if row.complete else "processing"
    conversation.payment_context = None
    row.response = (
        _status(row, "cancelled", "Черновик отменён.")
        if row.complete
        else _status(
            row,
            "processing",
            "Подтверждение сохранено. Уточняем статус поручения.",
            retry=True,
        )
    ).model_dump(mode="json")
    session.add(row)
    event(
        session,
        row.owner_id,
        row.conversation_id,
        trace,
        "payment.decision",
        "recorded",
        decision=row.decision,
        channel=row.channel,
        confirmationMethod="OTP_SMS" if row.decision == "confirm" else None,
        actionId=str(row.action_id),
        draftId=str(row.draft_id),
        draftVersion=row.version,
        amount=f"{card.amount:.2f}",
        currency=card.currency,
        assumptions=["Комиссия неизвестна."],
        sourceIds=[f"document:{card.sourceDocumentId}"]
        if card.sourceDocumentId is not None
        else [],
    )
    return row


async def _execute(
    session: AsyncSession, bank: BankGateway, decision_id: UUID
) -> Message:
    while True:
        async with session.begin():
            row = await session.get(
                PaymentDecision,
                decision_id,
                # Bank receipts reference this row from a separate transaction.
                with_for_update={"key_share": True},
                populate_existing=True,
            )
            assert row is not None
            if row.complete:
                return Message.model_validate(row.response)
            step = STEPS[row.stage]
            key = UUID(row.keys[step])
            call = uuid4()
            path = f"{bank.client_path}/documents"
            if step != "create":
                path += f"/{row.document_id}"
            if step == "sign":
                path += "/sign"
            status_code = None
            try:
                response = await bank.http.request(
                    "PATCH" if step == "patch" else "POST",
                    path,
                    headers={
                        "Authorization": bank.authorization,
                        "X-Request-ID": str(call),
                        "X-Idempotency-Key": str(key),
                        "X-Bubi-Decision": str(row.id),
                        "X-Bubi-Approval": approval_signature(row.id, step, key),
                    },
                    json=step_payload(row, step).model_dump(mode="json"),
                )
                status_code = response.status_code
                response.raise_for_status()
                if step == "create":
                    row.document_id = PaymentCreated.model_validate_json(
                        response.content
                    ).id
                else:
                    view = DocumentView.model_validate_json(response.content)
                    if view.id != row.document_id:
                        raise ValueError("Unexpected document")
            except (httpx.HTTPError, ValidationError, ValueError):
                retry = (
                    status_code is None
                    or status_code >= 500
                    or status_code == 401
                    or status_code < 300
                )
                message = _status(
                    row,
                    "processing" if retry else "rejected",
                    "Ответ банка не получен. Обновите диалог и повторите исходное решение."
                    if retry
                    else "Банк отклонил поручение. Подготовьте новый черновик.",
                    retry=retry,
                )
                await _save(session, row, message, complete=not retry)
                outcome = "unavailable" if retry else "rejected"
            else:
                row.stage += 1
                outcome = "ok"
                if step == "sign":
                    status, wording = {
                        17041: ("executed", "Поручение исполнено в симуляторе."),
                        17042: (
                            "rejected",
                            "Банк отклонил поручение. Списание не выполнено.",
                        ),
                        17020: ("accepted", "Поручение принято банком."),
                    }.get(view.status.id, ("processing", "Уточняем статус поручения."))
                    if status == "processing":
                        row.stage -= 1
                    if status == "rejected":
                        outcome = "rejected"
                    message = _status(
                        row, status, wording, retry=status == "processing"
                    )
                    await _save(session, row, message, complete=status != "processing")
                else:
                    message = _status(
                        row, "processing", "Уточняем статус поручения.", retry=True
                    )
                    await _save(session, row, message, complete=False)
            event(
                session,
                row.owner_id,
                row.conversation_id,
                row.trace_id,
                f"bank.{step}",
                outcome,
                call_id=call,
                httpStatus=status_code,
                draftId=str(row.draft_id),
                draftVersion=row.version,
                documentId=row.document_id,
                status=message.data["status"],
            )
            if outcome != "ok" or step == "sign":
                return message


async def _save(
    session: AsyncSession,
    row: PaymentDecision,
    message: Message,
    *,
    complete: bool,
) -> None:
    row.response = message.model_dump(mode="json")
    row.complete = complete
    if complete:
        draft = await session.get(PaymentDraft, row.draft_id)
        assert draft is not None
        draft.status = str(message.data["status"])
