from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank_gateway import BankGateway, BankReadError
from app.conversation_schemas import DraftView, Message
from app.forecast_input import (
    LABELS,
    ForecastContext,
    ForecastEntry,
    ForecastInput,
    ForecastKind,
    forecast_intent,
    merge_entry,
    now_minsk,
    parse_forecast,
)
from app.models import Conversation, PaymentDraft
from app.payment_input import PaymentContext, parse_payment
from app.payment_workflow import CENT, active_draft, draft_view
from app.schemas import BalanceView, PayDocRequisites
from app.services import CURRENCIES


class ForecastLine(BaseModel):
    date: date
    amount: Decimal
    source: str
    label: str
    estimated: bool = False


class Deficit(BaseModel):
    date: date
    amount: Decimal


class IncomeScenario(BaseModel):
    items: list[ForecastLine]
    remaining: Decimal
    firstDeficit: Deficit | None


class ForecastData(BaseModel):
    account: str
    currency: str
    asOf: datetime
    until: date
    balance: Decimal
    items: list[ForecastLine]
    remaining: Decimal
    firstDeficit: Deficit | None
    commission: None = None
    unknownExpenses: list[str]
    assumptions: list[str]
    incomeScenario: IncomeScenario | None


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _project(
    balance: Decimal,
    today: date,
    expenses: list[ForecastLine],
    incomes: list[ForecastLine],
) -> tuple[Decimal, Deficit | None]:
    daily: dict[date, Decimal] = defaultdict(Decimal, {today: Decimal(0)})
    for item in expenses:
        daily[item.date] -= item.amount
    for item in incomes:
        daily[item.date] += item.amount

    remaining = balance
    first_deficit = None
    for day, change in sorted(daily.items()):
        remaining += change
        if remaining < 0 and first_deficit is None:
            first_deficit = Deficit(date=day, amount=-remaining)
    return remaining, first_deficit


def _needs_draft(context: ForecastContext) -> bool:
    payment = context.entries.get("payment")
    return bool(
        payment
        and not payment.settled
        and payment.amount is None
        and not payment.document_id
    )


def _apply_inputs(context: ForecastContext, request: ForecastInput) -> None:
    if request.until is not None:
        context.until = request.until
    for kind, item in request.entries.items():
        previous = context.entries.get(kind)
        context.entries[kind] = merge_entry(previous, item) if previous else item


async def _account(
    context: ForecastContext,
    request: ForecastInput,
    draft: DraftView | None,
    bank: BankGateway,
) -> list[str]:
    if request.account is not None:
        if context.account and request.account != context.account:
            context.entries.clear()
        context.account, context.account_position = request.account, None
        context.account_required = False
        return []
    if request.account_position is not None:
        context.account_position = request.account_position
    if context.account_position is not None or (context.account is None and not draft):
        try:
            accounts = (await bank.profile()).accounts
        except BankReadError:
            if context.account_position is not None and context.account:
                context.account = None
                context.entries.clear()
            raise
        index = context.account_position
        if index is not None:
            account = accounts[index] if index < len(accounts) else None
            if context.account and account != context.account:
                context.entries.clear()
            context.account, context.account_position = account, None
            context.account_required = account is None
        elif len(accounts) == 1:
            context.account = accounts[0]
        return accounts
    if context.account is None and draft is not None:
        context.account = draft.payerAccount
    return []


async def _referenced_payments(
    context: ForecastContext,
    bank: BankGateway,
) -> dict[int, PayDocRequisites]:
    requested = {
        entry.document_id
        for entry in context.entries.values()
        if not entry.settled and entry.document_id is not None
    }
    if not requested:
        return {}
    try:
        return {
            doc.id: doc.requisites()
            for doc in await bank.history()
            if doc.id in requested
        }
    except (BankReadError, ValidationError, ValueError):
        return {}


def _line(
    kind: ForecastKind,
    context: ForecastContext,
    draft: DraftView | None,
    history: dict[int, PayDocRequisites],
    balance: BalanceView,
    today: date,
) -> tuple[ForecastLine | None, str | None]:
    entry = context.entries[kind]
    label = LABELS[kind]
    if entry.settled:
        return None, None
    amount, due = entry.amount, entry.due
    currency: str | None = entry.currency
    source = "user"
    if entry.document_id is not None:
        document = history.get(entry.document_id)
        if not document or document.payer_account != balance.accountNumber:
            return (
                None,
                f"{label}: документ недоступен по выбранному счёту. Укажите сумму.",
            )
        if not entry.estimate:
            # An executed bank payment is reflected in the opening balance.
            return None, None
        amount = document.amount
        currency = CURRENCIES.get(document.currency_code)
        source = f"document:{entry.document_id}"
    elif (
        kind == "payment"
        and amount is None
        and draft
        and draft.payerAccount == balance.accountNumber
    ):
        amount, currency, source = draft.amount, draft.currency, str(draft.draftId)
    if currency is not None and currency != balance.currency.alphaCode:
        return (
            None,
            f"{label}: валюта отличается от валюты счёта. Укажите сумму в валюте счёта.",
        )
    if due is None and kind == "payment":
        due = today
    if due is not None and context.until and due > context.until:
        return None, None
    if due is not None and due < today:
        return (
            None,
            f"{label}: дата уже прошла. Укажите новую дату или сообщите об оплате.",
        )
    if (
        amount is None
        or amount <= 0
        or amount >= Decimal(10000000000000)
        or due is None
    ):
        return None, f"{label}: укажите положительную сумму и дату."
    return ForecastLine(
        date=due,
        amount=_money(amount),
        source=source,
        label=label,
        estimated=entry.estimate,
    ), None


async def _calculate(
    context: ForecastContext,
    draft: DraftView | None,
    balance: BalanceView,
    bank: BankGateway,
    as_of: datetime,
    until: date,
) -> ForecastData:
    history = await _referenced_payments(context, bank)
    expenses: list[ForecastLine] = []
    incomes: list[ForecastLine] = []
    unknown: list[str] = []
    context.unresolved = []
    assumptions = [
        "Расчёт учитывает указанные расходы. Банковская комиссия неизвестна."
    ]
    for kind in context.entries:
        item, gap = _line(kind, context, draft, history, balance, as_of.date())
        if gap:
            context.unresolved.append(kind)
            (assumptions if kind == "income" else unknown).append(gap)
        if item:
            (incomes if kind == "income" else expenses).append(item)
            if kind == "payment" and context.entries[kind].due is None:
                assumptions.append("Платёж без указанной даты учтён на сегодня.")
            if item.estimated:
                assumptions.append(f"{item.label}: сумма взята из истории как оценка.")
    if not context.entries:
        unknown.append("Расходы не указаны. Назовите сумму и даты ожидаемых списаний.")
    expenses.sort(key=lambda item: item.date)
    incomes.sort(key=lambda item: item.date)
    current = _money(balance.balance)
    remaining, deficit = _project(current, as_of.date(), expenses, [])
    alternate = None
    if incomes:
        with_income, income_deficit = _project(current, as_of.date(), expenses, incomes)
        alternate = IncomeScenario(
            items=incomes,
            remaining=with_income,
            firstDeficit=income_deficit,
        )
    return ForecastData(
        account=balance.accountNumber,
        currency=balance.currency.alphaCode,
        asOf=as_of,
        until=until,
        balance=current,
        items=expenses,
        remaining=remaining,
        firstDeficit=deficit,
        unknownExpenses=unknown,
        assumptions=assumptions,
        incomeScenario=alternate,
    )


def _reply(
    trace_id: UUID,
    kind: Literal["forecast", "clarification", "error"],
    text: str,
    **data: object,
) -> Message:
    return Message.model_validate(
        {
            "messageId": uuid4(),
            "traceId": trace_id,
            "role": "assistant",
            "kind": kind,
            "text": text,
            "data": data,
        }
    )


async def _forecast(
    session: AsyncSession,
    conversation: Conversation,
    context: ForecastContext,
    request: ForecastInput,
    bank: BankGateway,
    trace_id: UUID,
    now: datetime,
    pending_payment: PaymentContext | None = None,
) -> Message:
    context.waiting = True
    if request.conflicting_entries:
        categories = ", ".join(
            dict.fromkeys(LABELS[kind] for kind in request.conflicting_entries)
        )
        return _reply(
            trace_id,
            "clarification",
            f"Найдено несколько сумм или дат для категории «{categories}». Укажите одно обязательство этой категории для расчёта.",
            missing=["expenses"],
        )
    if request.multiple_accounts:
        if context.account:
            context.entries.clear()
        context.account, context.account_position = None, None
        _apply_inputs(context, request)
        context.account_required = True
        return _reply(
            trace_id,
            "clarification",
            "Выберите один счёт для прогноза.",
            missing=["account"],
        )
    if pending_payment is not None:
        _apply_inputs(context, request)
        if request.invalid_date or context.until is None or context.until < now.date():
            context.until = None
            return _reply(
                trace_id,
                "clarification",
                "До какой даты посчитать прогноз?",
                missing=["until"],
            )
        return await _payer_forecast(
            context,
            pending_payment,
            request.account,
            bank,
            trace_id,
            now,
            context.until,
        )
    payment = request.entries.get("payment")
    prior_payment = context.entries.get("payment")
    if (
        prior_payment
        and prior_payment.draft_id
        and (not payment or (payment.amount is None and not payment.document_id))
    ):
        prior_draft = await session.get(PaymentDraft, prior_payment.draft_id)
        if (
            prior_draft is not None
            and prior_draft.conversation_id == conversation.id
            and prior_draft.owner_id == conversation.owner_id
            and prior_draft.status == "executed"
        ):
            prior_payment.settled = True
    draft = None
    if (
        payment
        and not payment.settled
        and payment.amount is None
        and not payment.document_id
    ) or _needs_draft(context):
        pending = await active_draft(session, conversation)
        draft = draft_view(pending) if pending else None
    try:
        accounts = await _account(
            context, request, None if context.account_required else draft, bank
        )
    except BankReadError:
        _apply_inputs(context, request)
        return _reply(
            trace_id,
            "error",
            "Список счетов недоступен. Расходы сохранены, повторите запрос.",
            code="BANK_READ_FAILED",
            step="accounts",
        )
    _apply_inputs(context, request)
    if (
        draft is not None
        and (tracked := context.entries.get("payment"))
        and not tracked.settled
        and tracked.amount is None
        and not tracked.document_id
        and draft.payerAccount == context.account
    ):
        tracked.draft_id = draft.draftId
    if request.invalid_date or (context.until and context.until < now.date()):
        context.until = None
        return _reply(
            trace_id,
            "clarification",
            "Укажите корректную дату прогноза и даты расходов.",
            missing=["until"],
        )
    missing = []
    if context.account is None or context.account_required:
        missing.append("account")
    if context.until is None:
        missing.append("until")
    if missing:
        prompt = {
            ("account",): "По какому счёту посчитать прогноз?",
            ("until",): "До какой даты посчитать прогноз?",
            ("account", "until"): "Укажите счёт и дату, до которой посчитать прогноз.",
        }[tuple(missing)]
        return _reply(
            trace_id, "clarification", prompt, missing=missing, accounts=accounts
        )

    account, until = context.account, context.until
    assert account is not None and until is not None
    try:
        balance = await bank.balance(account)
    except BankReadError as exc:
        if exc.status in {400, 403, 404}:
            context.account = None
            context.account_required = True
            return _reply(
                trace_id,
                "clarification",
                "По этому счёту остаток недоступен. Расходы сохранены, укажите другой счёт или повторите запрос с тем же счётом.",
                missing=["account"],
                accounts=accounts,
            )
        return _reply(
            trace_id,
            "error",
            "Остаток недоступен. Расходы сохранены, повторите запрос.",
            code="BANK_READ_FAILED",
            step="balance",
        )
    as_of = now_minsk()
    if until < as_of.date():
        context.until = None
        return _reply(
            trace_id,
            "clarification",
            "Дата прогноза уже прошла. Укажите новую дату.",
            missing=["until"],
        )
    data = await _calculate(context, draft, balance, bank, as_of, until)
    context.waiting = bool(data.unknownExpenses or context.unresolved)
    period = f"до {until:%d.%m.%Y}"
    if data.firstDeficit:
        text = (
            f"Первый дефицит {data.firstDeficit.amount:.2f} {data.currency} "
            f"возникнет {data.firstDeficit.date:%d.%m.%Y}. "
            f"Остаток {period} — {data.remaining:.2f} {data.currency} до неизвестных комиссий."
        )
    else:
        text = f"По известным расходам {period} останется {data.remaining:.2f} {data.currency} до неизвестных комиссий."
    if data.unknownExpenses:
        text = "Предварительный прогноз. " + text + " " + " ".join(data.unknownExpenses)
    return _reply(trace_id, "forecast", text, **data.model_dump(mode="json"))


async def _payer_forecast(
    context: ForecastContext,
    payment: PaymentContext,
    requested_account: str | None,
    bank: BankGateway,
    trace_id: UUID,
    now: datetime,
    until: date,
) -> Message:
    preview = context.model_copy(deep=True)
    existing_payment = preview.entries.get("payment")
    preview.entries["payment"] = ForecastEntry(
        amount=payment.amount,
        currency=payment.currency,
        due=existing_payment.due
        if existing_payment and _needs_draft(preview)
        else None,
    )
    accounts = []
    lines = []
    gaps: set[str] = set()
    expenses: list[str] = []
    try:
        eligible = (await bank.profile()).accounts
    except BankReadError:
        return _reply(
            trace_id,
            "error",
            "Список счетов недоступен. Повторите запрос.",
            code="BANK_READ_FAILED",
            step="accounts",
        )
    if requested_account is not None:
        eligible = [account for account in eligible if account == requested_account]
    for account in eligible:
        try:
            balance = await bank.balance(account)
        except BankReadError:
            lines.append(f"{account} — остаток недоступен.")
            continue
        if balance.currency.alphaCode != payment.currency:
            continue
        data = await _calculate(preview, None, balance, bank, now, until)
        if data.unknownExpenses:
            gaps.update(data.unknownExpenses)
            continue
        accounts.append(account)
        if not expenses:
            expenses = [
                f"{item.label.lower()} {item.amount:.2f} {data.currency}"
                for item in data.items
            ]
        result = (
            f"дефицит {data.firstDeficit.amount:.2f} {data.currency} с {data.firstDeficit.date:%d.%m.%Y}, "
            if data.firstDeficit
            else ""
        )
        lines.append(
            f"{account} — {result}остаток {data.remaining:.2f} {data.currency}."
        )
    if not accounts:
        if gaps:
            context.unresolved = preview.unresolved
            return _reply(
                trace_id, "clarification", " ".join(sorted(gaps)), missing=["expenses"]
            )
        return _reply(
            trace_id,
            "error",
            "Не удалось рассчитать остаток по подходящему счёту. Повторите запрос или укажите другой счёт для прогноза.",
            code="BANK_READ_FAILED",
            step="balance",
        )
    context.waiting = False
    context.payer_preview = False
    context.unresolved = []
    summary = (
        f"Прогноз до {until:%d.%m.%Y} до банковских комиссий. "
        f"Учтены расходы: {', '.join(expenses)}."
    )
    return _reply(
        trace_id,
        "clarification",
        "\n".join([summary, *lines, "Выберите счёт списания для черновика."]),
        missing=["payerAccount"],
        accounts=accounts,
    )


async def forecast_from_inputs(
    session: AsyncSession,
    conversation: Conversation,
    context: ForecastContext,
    request: ForecastInput,
    bank: BankGateway,
    trace_id: UUID,
) -> Message:
    return await _forecast(
        session, conversation, context, request, bank, trace_id, now_minsk()
    )


async def forecast_reply(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    text: str,
    trace_id: UUID,
    *,
    explicit_intent: bool = False,
    pending_payment: PaymentContext | None = None,
) -> Message | None:
    saved = conversation.forecast_context
    context = (
        ForecastContext.model_validate(saved)
        if saved is not None
        else ForecastContext()
    )
    if not explicit_intent and not forecast_intent(text):
        if not context.waiting:
            return None
        if parse_payment(text).intent is not None:
            context.waiting = False
            conversation.forecast_context = context.model_dump(mode="json")
            return None
    now = now_minsk()
    request = parse_forecast(text, now.date(), context)
    context.payer_preview = pending_payment is not None
    reply = await _forecast(
        session, conversation, context, request, bank, trace_id, now, pending_payment
    )
    conversation.forecast_context = context.model_dump(mode="json")
    return reply
