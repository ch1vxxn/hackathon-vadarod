import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, Field

from app.payment_input import (
    AMOUNT_TOKEN,
    IBAN,
    CurrencyCode,
    parse_amount,
    parse_currency,
)

MINSK = timezone(timedelta(hours=3))
ForecastKind = Literal["payment", "rent", "tax", "payroll", "other", "income"]
LABELS: dict[ForecastKind, str] = {
    "payment": "Платёж",
    "rent": "Аренда",
    "tax": "Налоги",
    "payroll": "Зарплата",
    "other": "Прочие расходы",
    "income": "Ожидаемое поступление",
}
_MONTHS = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]
_DAY = (
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}\.\d{{1,2}}\.\d{{4}}"
    rf"|\d{{1,2}}\s+(?:{'|'.join(_MONTHS)})(?:\s+\d{{4}})?|сегодня|завтра)"
)
_WEEKDAYS = (
    "понедельника",
    "вторника",
    "среды",
    "четверга",
    "пятницы",
    "субботы",
    "воскресенья",
)
_SHORT_DAY = r"\d{1,2}\.\d{1,2}"
_HORIZON = re.compile(
    rf"\b(?:до|по)\s+(?P<date>{_DAY}|{_SHORT_DAY}|{'|'.join(_WEEKDAYS)}|конца\s+месяца)\b"
)
_EXPENSE = re.compile(
    r"\b(?:(?P<rent>аренд\w*)|(?P<tax>налог\w*)|(?P<payroll>зарплат\w*)"
    r"|(?P<income>поступлен\w*|выручк\w*)"
    r"|(?P<other>расход\w*|обязательств\w*|дополнительн\w+\s+плат[её]ж\w*)"
    r"|(?P<payment>плат[её]ж\w*|оплат(?:а|у|ы|е|ой)|черновик\w*))\b"
)
_SETTLED = re.compile(
    r"(?<!не )\b(?:оплачен\w*|оплатил\w*|списал\w*|списан\w*|провед[её]н\w*|учт[её]н\w*)\b"
)
_FORECAST = re.compile(
    r"\b(?:с?прогноз\w*|хватит|достаточно ли|(?:сколько|что)\s+(?:денег\s+)?остан\w*"
    r"|остаток\s+(?:после|до)|(?:уйду|уйд[её]м|уйд[её]т)\s+в\s+минус)\b"
)


class ForecastEntry(BaseModel):
    amount: Decimal | None = None
    due: date | None = None
    currency: CurrencyCode | None = None
    document_id: int | None = None
    estimate: bool = False
    settled: bool = False
    draft_id: UUID | None = None


class ForecastContext(BaseModel):
    account: str | None = None
    account_position: int | None = None
    account_required: bool = False
    until: date | None = None
    entries: dict[ForecastKind, ForecastEntry] = Field(default_factory=dict)
    unresolved: list[ForecastKind] = Field(default_factory=list)
    waiting: bool = False
    payer_preview: bool = False


@dataclass
class ForecastInput:
    account: str | None = None
    account_position: int | None = None
    until: date | None = None
    entries: dict[ForecastKind, ForecastEntry] = field(default_factory=dict)
    conflicting_entries: list[ForecastKind] = field(default_factory=list)
    invalid_date: bool = False
    multiple_accounts: bool = False


def forecast_intent(text: str) -> bool:
    return bool(_FORECAST.search(text.casefold()))


def now_minsk() -> datetime:
    return datetime.now(MINSK)


def _date(text: str, today: date) -> date:
    if text in _WEEKDAYS:
        return today + timedelta(days=(_WEEKDAYS.index(text) - today.weekday()) % 7)
    if text == "сегодня":
        return today
    if text == "завтра":
        return today + timedelta(days=1)
    if text.startswith("конца"):
        return today.replace(day=monthrange(today.year, today.month)[1])
    if "-" in text:
        return date.fromisoformat(text)
    if "." in text:
        day, month, *year = map(int, text.split("."))
        return date(year[0] if year else today.year, month, day)
    day_text, month_name, *year_text = text.split()
    return date(
        int(year_text[0]) if year_text else today.year,
        _MONTHS.index(month_name) + 1,
        int(day_text),
    )


def _entry(fragment: str, today: date) -> ForecastEntry:
    day = re.search(rf"\b{_DAY}\b", fragment)
    day_text = day[0] if day else None
    if (
        not day
        and (short := re.search(rf"\b(?:на|к)\s+({_SHORT_DAY})\b", fragment))
        and re.search(AMOUNT_TOKEN, fragment[: short.start()])
    ):
        day = short
        day_text = short[1]
    document = re.search(r"\bдокумент\w*\s*№?\s*(\d{1,18})\b", fragment)
    amount_text = (
        f"{fragment[: day.start()]} {fragment[day.end() :]}" if day else fragment
    )
    amount_text = re.sub(rf"\b{IBAN.lower()}\b", " ", amount_text)
    if document:
        amount_text = amount_text.replace(document[0], " ", 1)
    amount_text = amount_text.strip().rstrip(".,;!?")
    number = re.search(AMOUNT_TOKEN, amount_text)
    amount = parse_amount(amount_text)
    if amount is None and number:
        amount = parse_amount(number[0])
    return ForecastEntry(
        amount=amount,
        due=_date(day_text, today) if day_text else None,
        currency=parse_currency(fragment),
        document_id=int(document[1]) if document else None,
        estimate=bool(document and re.search(r"\bоцен\w*|\bпо истории\b", fragment)),
        settled=bool(_SETTLED.search(fragment)),
    )


def parse_forecast(text: str, today: date, context: ForecastContext) -> ForecastInput:
    command = text.casefold().strip()
    result = ForecastInput()
    accounts = set(re.findall(rf"\b{IBAN}\b", command.upper()))
    result.multiple_accounts = len(accounts) > 1
    if len(accounts) == 1:
        result.account = next(iter(accounts))
    ordinal = re.search(
        r"\b(перв\w*|втор\w*|трет\w*)\s+сч[её]т\w*\b", command
    ) or re.fullmatch(r"(первый|второй|третий)[.!]?", command)
    if ordinal:
        result.account_position = ("пер", "вто", "тре").index(ordinal[1][:3])
    try:
        horizon = _HORIZON.search(command)
        if horizon:
            result.until = _date(horizon["date"], today)
            command = f"{command[: horizon.start()]} {command[horizon.end() :]}"
        else:
            label = _EXPENSE.search(command)
            heading = command[: label.start()] if label else command
            day = (
                re.fullmatch(rf"(?:на\s+)?({_DAY}|{_SHORT_DAY})[.!]?", command)
                or re.search(rf"\bна\s+({_DAY}|{_SHORT_DAY})\b", heading)
                or re.search(r"\b(сегодня|завтра)\b", heading)
            )
            if day:
                result.until = _date(day[1] if day.lastindex else day[0], today)

        labels = list(_EXPENSE.finditer(command))
        for index, label in enumerate(labels):
            kind = cast(ForecastKind, label.lastgroup)
            end = labels[index + 1].start() if index + 1 < len(labels) else len(command)
            entry = _entry(command[label.end() : end], today)
            start = labels[index - 1].end() if index else 0
            prefix = re.split(r"[;!?]|,(?!\d)", command[start : label.start()])[-1]
            if re.search(r"\bза\s+$", prefix):
                preceding = _entry(prefix, today)
                if preceding.amount is not None:
                    entry = merge_entry(
                        preceding,
                        entry.model_copy(update={"amount": None, "currency": None}),
                    )
                    if horizon is None and entry.due is not None:
                        result.until = max(result.until or entry.due, entry.due)
            previous = result.entries.get(kind)
            if previous and (
                (previous.due and entry.due and previous.due != entry.due)
                or (
                    previous.amount is not None
                    and entry.amount is not None
                    and previous.amount != entry.amount
                )
            ):
                result.conflicting_entries.append(kind)
            if previous and not entry.settled:
                entry = merge_entry(previous, entry)
            result.entries[kind] = entry
        if not labels and context.waiting and result.until is None:
            incomplete = context.unresolved or [
                kind
                for kind, entry in context.entries.items()
                if not entry.settled
                and not (entry.document_id and not entry.estimate)
                and (entry.amount is None or (kind != "payment" and entry.due is None))
            ]
            if len(incomplete) == 1 and re.fullmatch(
                rf"{AMOUNT_TOKEN}(?:\s+\w+)?(?:\s+(?:на\s+)?{_DAY})?[.!]?", command
            ):
                result.entries[incomplete[0]] = _entry(command, today)
    except ValueError:
        result.invalid_date = True
    return result


def merge_entry(previous: ForecastEntry, update: ForecastEntry) -> ForecastEntry:
    if update.settled:
        return update
    if previous.settled:
        return (
            update
            if update.amount is not None or update.due or update.document_id
            else previous
        )
    return ForecastEntry(
        amount=update.amount if update.amount is not None else previous.amount,
        due=update.due or previous.due,
        currency=update.currency or previous.currency,
        document_id=(
            update.document_id
            if update.amount is not None or update.document_id is not None
            else previous.document_id
        ),
        estimate=(
            update.estimate
            if update.amount is not None or update.document_id is not None
            else previous.estimate
        ),
        draft_id=previous.draft_id
        if update.amount is None and update.document_id is None
        else None,
    )
