import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import JsonValue, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.bank_gateway import BankGateway, BankReadError
from app.conversation_schemas import DraftDetails, DraftView, Message
from app.models import Conversation, PaymentDecision, PaymentDraft
from app.payment_input import (
    IBAN,
    Intent,
    PaymentContext,
    PaymentInput,
    parse_payment,
    recipient_words,
)
from app.schemas import CounterpartyView, DocumentView, PayDocRequisites
from app.services import CURRENCIES

CENT = Decimal("0.01")
PENDING = "pending_confirmation"
BANK_STEPS = {
    "documents": "историю платежей",
    "counterparties": "реквизиты контрагентов",
    "accounts": "счета клиента",
    "balance": "остаток по счёту",
}


async def active_draft(
    session: AsyncSession, conversation: Conversation
) -> PaymentDraft | None:
    drafts = await session.scalars(
        select(PaymentDraft).where(
            PaymentDraft.conversation_id == conversation.id,
            PaymentDraft.owner_id == conversation.owner_id,
            PaymentDraft.status == PENDING,
        )
    )
    return drafts.one_or_none()


async def last_executed_payment(
    session: AsyncSession, conversation: Conversation
) -> PaymentDecision | None:
    query = (
        select(PaymentDecision)
        .where(
            PaymentDecision.conversation_id == conversation.id,
            PaymentDecision.owner_id == conversation.owner_id,
            PaymentDecision.complete.is_(True),
            PaymentDecision.response["data"]["status"].as_string() == "executed",
            PaymentDecision.document_id.is_not(None),
        )
        .order_by(PaymentDecision.created_at.desc(), PaymentDecision.id.desc())
        .limit(1)
    )
    return (await session.scalars(query)).one_or_none()


def draft_view(draft: PaymentDraft) -> DraftView:
    return DraftView.model_validate(
        {
            **draft.details,
            "draftId": draft.id,
            "version": draft.version,
            "status": draft.status,
        }
    )


def _message(
    trace_id: UUID,
    kind: Literal["clarification", "search_result", "draft", "error"],
    text: str,
    data: dict[str, JsonValue],
) -> Message:
    return Message(
        messageId=uuid4(),
        traceId=trace_id,
        role="assistant",
        kind=kind,
        text=text,
        data=data,
        actions=["confirm", "cancel"] if kind == "draft" else [],
    )


def _clarify(
    trace_id: UUID,
    context: PaymentContext,
    missing: list[str],
    text: str,
    **data: JsonValue,
) -> Message:
    context.missing = missing
    return _message(trace_id, "clarification", text, {"missing": list(missing), **data})


def _context(
    previous: PaymentContext | None,
    request: PaymentInput,
    active: PaymentDraft | None,
) -> PaymentContext | None:
    if request.intent == "edit" and active is not None:
        if previous and previous.editing_draft == active.id and previous.missing:
            return previous
        card = draft_view(active)
        return PaymentContext(
            intent="draft",
            amount=card.amount,
            currency=card.currency,
            payer_iban=card.payerAccount,
            recipient_unp=card.recipientUnp,
            recipient_iban=card.recipientAccount,
            purpose=card.purpose,
            source_document_id=card.sourceDocumentId,
            from_directory=card.sourceDocumentId is None,
            editing_draft=card.draftId,
        )
    if request.intent == "search":
        return PaymentContext(intent="search")
    if request.intent == "search_then_draft":
        return PaymentContext(intent="draft")
    if request.intent == "draft":
        if (
            previous
            and previous.missing
            and previous.intent == "draft"
            and not previous.editing_draft
        ):
            return previous
        if previous and previous.intent == "search" and previous.source_document_id:
            return PaymentContext(
                intent="draft",
                recipient_unp=previous.recipient_unp,
                source_document_id=previous.source_document_id,
                latest=previous.latest,
                date_from=previous.date_from,
                date_to=previous.date_to,
            )
        return PaymentContext(intent="draft")
    if request.intent is None and previous and previous.missing:
        return previous
    return None


def _choose_recipient(
    names: dict[str, str],
    text: str,
    request: PaymentInput,
    context: PaymentContext,
) -> list[str]:
    if request.recipient_unp:
        return [request.recipient_unp]
    words = recipient_words(
        re.split(
            r"\bназначение\s*(?:[:=]|\bна\b)", text, maxsplit=1, flags=re.IGNORECASE
        )[0]
    )
    matches = [
        unp
        for unp, name in names.items()
        if (tokens := recipient_words(name)) and tokens <= words
    ]
    if len(matches) > 1:
        # A longer legal name can contain a shorter one.
        size = max(len(recipient_words(names[unp])) for unp in matches)
        return [unp for unp in matches if len(recipient_words(names[unp])) == size]
    if matches:
        return matches
    if re.search(
        r"\b(?:ооо|оао|зао|уп)\s+[\w«]|\bполучател\w*\s+на\b", text, re.IGNORECASE
    ):
        return []
    return [context.recipient_unp] if context.recipient_unp else []


def _update_context(context: PaymentContext, request: PaymentInput) -> None:
    if request.amount_delta is not None and context.amount is not None:
        context.amount += request.amount_delta
    if request.amount is not None:
        # A numeric answer selecting a document is parsed separately.
        context.amount = request.amount
        if context.from_directory:
            context.amount_needs_currency = request.currency is None
    if request.currency is not None:
        context.currency = request.currency
        context.amount_needs_currency = False
    if request.date_from is not None:
        context.date_from, context.date_to = request.date_from, request.date_to
        context.source_document_id = None
    if request.latest:
        context.latest = True
        if request.document_id is None:
            context.source_document_id = None
    if request.iban:
        context.payer_iban = request.iban
        context.account_position = None
        context.same_account = False
    if request.account_position is not None:
        context.account_position = request.account_position
        context.payer_iban = None
        context.same_account = False
    if request.same_account:
        context.payer_iban = None
        context.account_position = None
        context.same_account = True
    if request.recipient_iban:
        context.recipient_iban = request.recipient_iban
    if request.same_contract:
        context.same_contract = True
        context.purpose = None
    if request.purpose:
        context.purpose = request.purpose


def _operation_time(item: PayDocRequisites) -> datetime:
    return (
        item.executed_at.replace(tzinfo=None)
        if item.executed_at
        else datetime.combine(
            item.doc_date,
            datetime.min.time(),
        )
    )


def _search_item(
    doc: DocumentView, operation: PayDocRequisites
) -> dict[str, JsonValue]:
    return {
        "documentId": doc.id,
        "date": _operation_time(operation).date().isoformat(),
        "amount": format(operation.amount, ".2f"),
        "currency": CURRENCIES.get(operation.currency_code, operation.currency_code),
        "purpose": operation.purpose,
        "status": doc.status.name,
        "recipientName": operation.recipient_name,
    }


async def _prepare(
    session: AsyncSession,
    conversation: Conversation,
    context: PaymentContext,
    active: PaymentDraft | None,
    doc: DocumentView | None,
    operation: PayDocRequisites | None,
    counterparties: list[CounterpartyView],
    bank: BankGateway,
    trace_id: UUID,
) -> Message:
    if (
        context.amount is None
        or context.amount <= 0
        or context.amount >= Decimal(10000000000000)
    ):
        return _clarify(
            trace_id,
            context,
            ["amount"],
            "Укажите положительную сумму платежа.",
            reason="invalid_amount",
        )
    purpose = context.purpose
    source_id = doc.id if doc else None
    if not purpose and context.same_contract and operation:
        agreement = re.search(
            r"\bдоговор[ауеом]*\s*№\s*([0-9A-Za-zА-Яа-я/-]+)",
            operation.purpose,
            re.IGNORECASE,
        )
        if agreement:
            purpose = f"Оплата по договору № {agreement[1]}"
    if not purpose:
        return _clarify(
            trace_id,
            context,
            ["purpose"],
            "Укажите актуальное назначение платежа.",
            sourceDocumentId=source_id,
        )

    choices = [
        entry
        for entry in counterparties
        if entry.unp == context.recipient_unp
        and re.fullmatch(IBAN, entry.account)
        and re.fullmatch(r"[A-Z0-9]{8}(?:[A-Z0-9]{3})?", entry.bic)
        and re.fullmatch(r"[0-9]{9}", entry.unp)
    ]
    recipient_iban = context.recipient_iban or (
        operation.recipient_account if operation else None
    )
    matching = [entry for entry in choices if entry.account == recipient_iban]
    if not matching and not context.recipient_iban and len(choices) == 1:
        matching = choices
    if len(matching) != 1:
        return _clarify(
            trace_id,
            context,
            ["recipientAccount"],
            "Выберите счёт получателя из справочника."
            if choices
            else "В справочнике нет проверенных реквизитов получателя. Уточните получателя.",
            accounts=[entry.account for entry in choices],
            sourceDocumentId=source_id,
        )
    recipient = matching[0]

    accounts = (await bank.profile()).accounts
    payer = context.payer_iban
    if context.same_account and operation:
        payer = operation.payer_account
    elif context.account_position is not None:
        if context.account_position < len(accounts):
            payer = accounts[context.account_position]
    elif payer is None and len(accounts) == 1:
        payer = accounts[0]
    if payer is None or payer not in accounts:
        return _clarify(
            trace_id,
            context,
            ["payerAccount"],
            "Укажите счёт списания.",
            accounts=list(accounts),
            suggestedAccount=operation.payer_account
            if operation and operation.payer_account in accounts
            else None,
            sourceDocumentId=source_id,
        )
    try:
        balance = await bank.balance(payer)
    except BankReadError as exc:
        if exc.status == 404:
            return _clarify(
                trace_id,
                context,
                ["payerAccount"],
                "По этому счёту нет данных об остатке. Укажите другой счёт.",
                accounts=list(accounts),
            )
        raise
    if balance.currency.alphaCode != context.currency:
        return _clarify(
            trace_id,
            context,
            ["payerAccount", "currency"],
            "Валюта счёта отличается от валюты платежа. Укажите счёт или валюту.",
            accounts=list(accounts),
        )
    amount = context.amount.quantize(CENT, rounding=ROUND_HALF_UP)
    if amount > balance.balance:
        deficit = amount - balance.balance
        return _clarify(
            trace_id,
            context,
            ["amount", "payerAccount"],
            f"Не хватает {deficit:.2f} {context.currency}. Укажите другую сумму или счёт.",
            deficit=format(deficit, ".2f"),
            currency=context.currency,
        )
    details = DraftDetails(
        amount=amount,
        currency=context.currency,
        payerAccount=payer,
        purpose=purpose,
        recipientName=recipient.name,
        recipientAccount=recipient.account,
        recipientUnp=recipient.unp,
        recipientBic=recipient.bic,
        sourceDocumentId=source_id,
        availableBalance=balance.balance.quantize(CENT),
    )
    payload = details.model_dump(mode="json")
    if active is not None and active.id == context.editing_draft:
        draft = active
        if any(
            draft.details.get(key) != value
            for key, value in payload.items()
            if key != "availableBalance"
        ):
            draft.version += 1
        draft.details = payload
    else:
        if active is not None:
            active.status = "superseded"
        draft = PaymentDraft(
            id=uuid4(),
            conversation_id=conversation.id,
            owner_id=conversation.owner_id,
            version=1,
            status=PENDING,
            details=payload,
        )
        session.add(draft)
    context.missing = []
    return _message(
        trace_id,
        "draft",
        f"Демочерновик на {amount:.2f} {context.currency} для «{recipient.name}» готов.",
        draft_view(draft).model_dump(mode="json"),
    )


async def payment_reply(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    text: str,
    trace_id: UUID,
    *,
    intent: Intent | None = None,
    executed: PaymentDecision | None = None,
    from_directory: bool = False,
) -> Message:
    previous = (
        PaymentContext.model_validate(conversation.payment_context)
        if conversation.payment_context
        else None
    )
    request = parse_payment(
        text,
        missing=previous.missing if previous and not from_directory else None,
        from_directory=from_directory or bool(previous and previous.from_directory),
    )
    if intent is not None:
        request.intent = intent
    repeat = request.intent == "repeat"
    active = (
        await active_draft(session, conversation)
        if request.intent in {"draft", "search_then_draft", "edit", "repeat"}
        or previous
        and previous.missing
        else None
    )
    context: PaymentContext | None
    if from_directory:
        context = PaymentContext(intent="draft", from_directory=True)
    elif repeat:
        if executed is None:
            return _message(
                trace_id,
                "clarification",
                "В этом диалоге ещё нет исполненного платежа. Укажите получателя или номер исходного документа.",
                {"missing": ["recipient", "documentId"]},
            )
        if (
            request.invalid_period
            or request.date_from is not None
            or request.document_id is not None
            and request.document_id != executed.document_id
        ):
            return _message(
                trace_id,
                "clarification",
                "Уточните исходный платёж. Можно сначала найти его по номеру документа или периоду.",
                {"missing": ["documentId"]},
            )
        previous_card = DraftDetails.model_validate(executed.snapshot.get("details"))
        context = PaymentContext(
            intent="draft",
            amount=previous_card.amount,
            currency=previous_card.currency,
            payer_iban=previous_card.payerAccount,
            recipient_unp=previous_card.recipientUnp,
            recipient_iban=previous_card.recipientAccount,
            purpose=previous_card.purpose,
        )
        request.same_contract = False
    else:
        context = _context(previous, request, active)
    if context is None:
        return _message(
            trace_id,
            "clarification",
            "Уточните, какую операцию вы хотите выполнить.",
            {"missing": ["intent"]},
        )
    _update_context(context, request)
    if repeat and executed is not None:
        context.source_document_id = executed.document_id
    if request.intent == "edit":
        if re.search(r"\bсумм\w*", text, re.IGNORECASE) and (
            request.amount is None and request.amount_delta is None
        ):
            context.amount = None
        if re.search(r"\bназначени\w*", text, re.IGNORECASE) and (
            not request.purpose and not request.same_contract
        ):
            context.purpose = None
            context.same_contract = False
    try:
        reply = await _process(
            session, conversation, context, request, active, bank, text, trace_id
        )
    except BankReadError as exc:
        recovery = "Повторите запрос."
        if exc.step == "documents":
            recovery += " Пока история недоступна, можно рассчитать прогноз по известным расходам."
        reply = _message(
            trace_id,
            "error",
            f"Не удалось получить {BANK_STEPS[exc.step]}. {recovery}",
            {"code": "BANK_READ_FAILED", "step": exc.step},
        )
        if not context.missing:
            context.missing = ["retry"]
    conversation.payment_context = context.model_dump(mode="json")
    return reply


async def _process(
    session: AsyncSession,
    conversation: Conversation,
    context: PaymentContext,
    request: PaymentInput,
    active: PaymentDraft | None,
    bank: BankGateway,
    text: str,
    trace_id: UUID,
) -> Message:
    if request.invalid_period and not context.from_directory:
        return _clarify(trace_id, context, ["period"], "Уточните даты периода.")
    try:
        history = (
            [(doc, doc.requisites()) for doc in await bank.history()]
            if not context.from_directory
            else []
        )
    except (ValidationError, ValueError) as exc:
        raise BankReadError("documents") from exc
    counterparties = await bank.counterparties()
    names = {item.recipient_unp: item.recipient_name for _, item in history}
    names.update({item.unp: item.name for item in counterparties})

    requested_doc = next(
        (pair for pair in history if pair[0].id == request.document_id), None
    )
    if (
        not context.from_directory
        and request.document_id is not None
        and requested_doc is None
    ):
        return _clarify(
            trace_id,
            context,
            ["documentId"],
            "Платёж с этим ID не найден. Укажите другой ID.",
        )
    recipients = _choose_recipient(names, text, request, context)
    if context.from_directory:
        recipients = [unp for unp in recipients if unp in names]
    if (
        requested_doc
        and request.recipient_unp is None
        and ("documentId" in context.missing or not recipients)
    ):
        recipients = [requested_doc[1].recipient_unp]
    if request.intent == "repeat" and recipients != [context.recipient_unp]:
        return _clarify(
            trace_id,
            context,
            ["recipient"],
            "Получатель отличается от прошлого платежа или не определён. Уточните, какой платёж повторить.",
        )
    invalid_amount = (
        context.intent == "draft" and context.amount is not None and context.amount <= 0
    )
    if len(recipients) != 1:
        if recipients:
            context.recipient_unp = None
            context.source_document_id = None
            return _clarify(
                trace_id,
                context,
                ["recipient"],
                "Найдено несколько получателей. Укажите название или УНП.",
                candidates=[{"name": names[unp], "unp": unp} for unp in recipients],
            )
        context.recipient_unp = None
        context.source_document_id = None
        missing = ["recipient"]
        if context.intent == "draft" and (context.amount is None or invalid_amount):
            missing.append("amount")
        if invalid_amount:
            return _clarify(
                trace_id,
                context,
                missing,
                "Укажите получателя и положительную сумму.",
                reason="invalid_amount",
            )
        return _clarify(
            trace_id,
            context,
            missing,
            "Укажите получателя и сумму."
            if "amount" in missing
            else "Получатель не найден в справочнике. Уточните название или УНП."
            if context.from_directory
            else "Уточните название или УНП получателя. Можно указать другой период.",
        )

    if context.recipient_unp and context.recipient_unp != recipients[0]:
        context.source_document_id = None
        context.recipient_iban = request.recipient_iban
        context.purpose = request.purpose
    context.recipient_unp = recipients[0]
    if request.document_id is not None:
        context.source_document_id = request.document_id
    if invalid_amount:
        return _clarify(
            trace_id,
            context,
            ["amount"],
            "Укажите положительную сумму платежа.",
            reason="invalid_amount",
        )
    if (
        context.intent == "draft"
        and "amount" in context.missing
        and context.amount is None
    ):
        return _clarify(trace_id, context, ["amount"], "Укажите сумму платежа.")
    if context.from_directory:
        if context.amount is not None and context.amount_needs_currency:
            amount = format(context.amount.normalize(), "f")
            return _clarify(
                trace_id,
                context,
                ["currency"],
                f"Сумма {amount} BYN? Укажите валюту, например «BYN», или введите сумму с валютой.",
            )
        return await _prepare(
            session,
            conversation,
            context,
            active,
            None,
            None,
            counterparties,
            bank,
            trace_id,
        )
    matches = [
        (doc, item)
        for doc, item in history
        if item.recipient_unp == context.recipient_unp
        and (context.source_document_id is None or doc.id == context.source_document_id)
        and (
            context.date_from is None
            or _operation_time(item).date() >= context.date_from
        )
        and (context.date_to is None or _operation_time(item).date() <= context.date_to)
    ]
    emit(
        "payment.search",
        "ok" if matches else "empty",
        dateFrom=context.date_from.isoformat() if context.date_from else None,
        dateTo=context.date_to.isoformat() if context.date_to else None,
        recipientUnp=context.recipient_unp,
        matches=len(matches),
    )
    if not matches:
        context.source_document_id = None
        return _clarify(
            trace_id,
            context,
            ["period", "recipient"],
            "Исполненные платежи не найдены. Укажите другой период или получателя.",
        )
    matches.sort(key=lambda pair: _operation_time(pair[1]), reverse=True)
    if context.latest and len(matches) > 1:
        top = _operation_time(matches[0][1])
        matches = [pair for pair in matches if _operation_time(pair[1]) == top]
    if len(matches) > 1:
        return _clarify(
            trace_id,
            context,
            ["documentId"],
            "Найдено несколько платежей. Укажите ID документа.",
            items=[_search_item(doc, item) for doc, item in matches],
        )
    doc, operation = matches[0]
    context.source_document_id = doc.id
    if context.intent == "search":
        context.missing = []
        item = _search_item(doc, operation)
        date_label = "Дата исполнения" if operation.executed_at else "Дата документа"
        return _message(
            trace_id,
            "search_result",
            f"Найден платёж «{operation.recipient_name}» на {item['amount']} {item['currency']}. "
            f"{date_label} — {item['date']}.",
            {"items": [item]},
        )
    return await _prepare(
        session,
        conversation,
        context,
        active,
        doc,
        operation,
        counterparties,
        bank,
        trace_id,
    )
