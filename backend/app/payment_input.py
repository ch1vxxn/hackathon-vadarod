import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Intent = Literal["search", "draft", "search_then_draft", "edit", "repeat"]
CurrencyCode = Literal["BYN", "RUB", "USD", "EUR"]
IBAN = r"BY[0-9]{2}[A-Z0-9]{24}"
BYN_CURRENCY = r"byn|бун(?:а|ов)?|белорусск[а-яё ]+руб[а-яё]*|руб[а-яё]*"
_CURRENCY = rf"{BYN_CURRENCY}|RUB|USD|EUR|российск[а-яё ]+руб[а-яё]*|доллар[а-яё]*|евро"
_NUMBER = (
    r"[+\-−]?(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]{1,15})(?:[.,][0-9]{1,2})?"
)
_WORD_AMOUNT = r"полторы тысячи|(?:одну? )?тысяч[ау]|две тысячи|три тысячи"
AMOUNT_TOKEN = rf"(?<![\w.,+\-−])(?P<amount>{_NUMBER}|{_WORD_AMOUNT})(?![\d.,])"
DIRECT_TRANSFER = re.compile(
    rf"^(?:пожалуйста[,\s]+)?(?:переведи(?:те)?\s+|"
    rf"перевод\s+[а-яёa-z«\"][а-яёa-z«»\"\s-]*\s+{AMOUNT_TOKEN}(?!\w))"
)
_SAME_CONTRACT = re.compile(r"\bпо тому же договору|\bто же назначение")
_PAYMENT_CHAIN = re.compile(
    r"^(?P<source>(?:пожалуйста[,\s]+)?(?:найди|поищи|отыщи|покажи|посмотри|подними)(?:те)?"
    r"\s+.*?\b(?:оплат|плат[её]ж|перевод|операци|документ|поручени)\w*.*?)"
    r"(?:\s+(?:а\s+)?(?:и(?:\s+(?:потом|затем|после этого))?|потом|затем|после этого)\s+"
    r"|[,;]\s*(?:а\s+)?(?:(?:и|затем|потом|после этого)\s+)?)"
    r"(?:подготовь|оформи|создай|сформируй|собери)(?:те)?\s+(?P<draft>.+)"
)
_DATE = r"(?<!\d)(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})(?!\d)"
_MONTHS = [
    "январ",
    "феврал",
    "март",
    "апрел",
    "ма",
    "июн",
    "июл",
    "август",
    "сентябр",
    "октябр",
    "ноябр",
    "декабр",
]


class PaymentInput(BaseModel):
    intent: Intent | None = None
    amount: Decimal | None = None
    currency: CurrencyCode | None = None
    amount_delta: Decimal | None = None
    date_from: date | None = None
    date_to: date | None = None
    invalid_period: bool = False
    document_id: int | None = None
    recipient_unp: str | None = None
    iban: str | None = None
    recipient_iban: str | None = None
    account_position: int | None = None
    same_account: bool = False
    same_contract: bool = False
    latest: bool = False
    purpose: str | None = None


class PaymentContext(BaseModel):
    from_directory: bool = False
    amount_needs_currency: bool = False
    intent: Literal["search", "draft"]
    amount: Decimal | None = None
    currency: CurrencyCode = "BYN"
    date_from: date | None = None
    date_to: date | None = None
    recipient_unp: str | None = None
    recipient_iban: str | None = None
    payer_iban: str | None = None
    account_position: int | None = None
    source_document_id: int | None = None
    same_account: bool = False
    same_contract: bool = False
    latest: bool = False
    purpose: str | None = None
    editing_draft: UUID | None = None
    missing: list[str] = Field(default_factory=list)


def is_payment_history_question(text: str) -> bool:
    return bool(
        re.match(r"^(?:а\s+)?(?:когда|сколько)\b", text)
        and re.search(
            r"\b(?:платил[аи]?|оплатил[аи]?|заплатил[аи]?|перев[её]л|перевела|перевели|перечислил[аи]?)\b",
            text,
        )
    )


def _intent(text: str) -> Intent | None:
    if re.fullmatch(r"повтори(?:ть)? запрос[.!]?", text):
        return None
    if re.search(
        r"\b(?:измен|поменя|замен|исправ|увелич|уменьш)\w*|\b(?:больше|меньше)\b", text
    ):
        return "edit"
    if DIRECT_TRANSFER.match(text) or re.search(
        r"\b(?:подготов|созда|созд|сдела|сформ|оплатить|оплати|заплати|перевед|повтори)\w*|\bнов\w*\s+плат[её]ж",
        text,
    ):
        return "draft"
    if re.search(
        r"\b(?:найд|найт|покаж|ищ|поиск)\w*|\bпоследн\w+\s+(?:оплат|плат[её]ж)", text
    ):
        return "search"
    return None


def parse_currency(text: str) -> CurrencyCode | None:
    if re.search(r"\b(?:rub|российск[а-яё]*\s+руб[а-яё]*)\b", text):
        return "RUB"
    if re.search(r"\b(?:usd|доллар[а-яё]*)\b", text):
        return "USD"
    if re.search(r"\b(?:eur|евро)\b", text):
        return "EUR"
    if re.search(rf"\b(?:{BYN_CURRENCY})\b", text):
        return "BYN"
    return None


def parse_amount(text: str, *, allow_leading: bool = False) -> Decimal | None:
    # Payment IDs, dates and agreement numbers are not amounts.
    without_dates = re.sub(_DATE, " ", text).strip()
    match = (
        re.search(rf"{AMOUNT_TOKEN}\s*(?:{_CURRENCY})\b", without_dates, re.IGNORECASE)
        or re.search(
            rf"\b(?:на|сумм[ауе])\s*[:=]?\s*{AMOUNT_TOKEN}(?!\w)",
            without_dates,
            re.IGNORECASE,
        )
        or re.fullmatch(AMOUNT_TOKEN, without_dates, re.IGNORECASE)
    )
    if match is None and allow_leading:
        match = re.match(rf"{AMOUNT_TOKEN}(?=\s|$)", without_dates, re.IGNORECASE)
    if match is None:
        return None
    value = match["amount"].lower()
    if value.endswith(("тысяч", "тысяча", "тысячу", "тысячи")):
        return Decimal(
            {"полторы": 1500, "две": 2000, "три": 3000}.get(value.split()[0], 1000)
        )
    return Decimal(re.sub(r"\s+", "", value).replace(",", ".").replace("−", "-"))


def _period(text: str, today: date) -> tuple[date | None, date | None]:
    found = re.findall(_DATE, text)
    if found:
        days = [
            date.fromisoformat(item)
            if "-" in item
            else datetime.strptime(item, "%d.%m.%Y").date()
            for item in found
        ]
        if len(days) > 2 or days[0] > days[-1]:
            raise ValueError("Invalid date range")
        return days[0], days[-1]
    if re.search(r"\b(?:за|с|по)\s+\d{1,2}\.\d{1,2}\b", text):
        raise ValueError("Date must include a year")
    match = re.search(r"\bза\s+([а-яё]+)(?:\s+([0-9]{4})\b)?", text)
    if match:
        for month, stem in enumerate(_MONTHS, 1):
            if match[1].startswith(stem) and (
                month != 5 or match[1] in {"май", "мая", "мае"}
            ):
                year = int(match[2]) if match[2] else today.year - (month > today.month)
                return date(year, month, 1), date(
                    year, month, monthrange(year, month)[1]
                )
    relative = re.search(
        r"\bза\s+последн\w+\s+([1-9]\d{0,2})\s+(?:день|дня|дней)\b", text
    )
    if relative:
        return today - timedelta(days=int(relative[1]) - 1), today
    if re.search(r"\bза\s+последн\w+\s+месяц\b", text):
        return today - timedelta(days=29), today
    return None, None


def parse_payment(
    text: str, *, missing: list[str] | None = None, from_directory: bool = False
) -> PaymentInput:
    requested = missing or []
    purpose = re.search(r"\bназначение\s*(?:[:=]|\bна\b)\s*(.+)", text, re.IGNORECASE)
    purpose_text = purpose[1].strip(' «»"') if purpose else None
    command = text[: purpose.start()] if purpose else text
    command = command.casefold().strip()
    chain = _PAYMENT_CHAIN.match(command)
    if chain and not (
        re.search(r"\b(?:плат[её]ж|черновик|поручени)\w*", chain["draft"])
        or _SAME_CONTRACT.search(chain["draft"])
        or re.match(AMOUNT_TOKEN, chain["draft"])
    ):
        chain = None
    search_text = chain["source"] if chain else command
    draft_text = chain["draft"] if chain else command
    result = PaymentInput(
        intent="search_then_draft" if chain else _intent(command),
        currency=parse_currency(draft_text),
        purpose=purpose_text,
        same_contract=bool(_SAME_CONTRACT.search(draft_text)),
        same_account=bool(re.search(r"\bс того же сч[её]та", command)),
        latest=bool(re.search(r"(?<!за )\bпоследн\w*|\bсам\w*\s+свеж", search_text)),
    )
    document = re.search(r"\bдокумент[а-яё]*\s*№?\s*([0-9]{1,18})\b", command)
    if not document and "documentId" in requested:
        document = re.fullmatch(r"([0-9]{1,18})", command)
    if document:
        result.document_id = int(document[1])
    unp = re.search(r"\bунп\s*[:№]?\s*([0-9]{9})\b", command)
    if not unp and "recipient" in requested:
        unp = re.fullmatch(r"([0-9]{9})", command)
    if unp:
        result.recipient_unp = unp[1]
    amount_text = command
    for reference in sorted(
        (match for match in (document, unp) if match),
        key=lambda match: match.start(),
        reverse=True,
    ):
        amount_text = (
            amount_text[: reference.start()]
            + " " * len(reference[0])
            + amount_text[reference.end() :]
        )
    if chain:
        amount_text = amount_text[chain.start("draft") :]
    result.amount = parse_amount(amount_text, allow_leading=chain is not None)
    if (
        from_directory
        and (
            result.intent == "draft"
            or result.intent is None
            and any(field in requested for field in ("recipient", "amount", "currency"))
        )
        and result.amount is None
        and not result.currency
    ):
        short_reply = re.fullmatch(
            rf'[а-яёa-z«"][а-яёa-z«»"\s-]*\s+{AMOUNT_TOKEN}[!?]?',
            amount_text.strip(),
        )
        if short_reply:
            result.amount = parse_amount(short_reply["amount"])
    if result.amount is not None and re.search(r"\b(?:больше|меньше)\b", draft_text):
        result.amount_delta = (
            -result.amount if "меньше" in draft_text else result.amount
        )
        result.amount = None
    accounts = re.findall(rf"\b{IBAN}\b", command.upper())
    if len(accounts) == 1:
        if "recipientAccount" in requested or re.search(
            r"\bсч[её]т получателя\b", command
        ):
            result.recipient_iban = accounts[0]
        else:
            result.iban = accounts[0]
    ordinal = re.search(r"\bсо?\s+(первого|второго|третьего)\s+сч[её]та\b", command)
    if not ordinal and "payerAccount" in requested:
        ordinal = re.fullmatch(r"(?:со?\s+)?(первого|второго|третьего)[.!]?", command)
    if ordinal:
        result.account_position = ("первого", "второго", "третьего").index(ordinal[1])
    if (
        purpose_text is None
        and "purpose" in requested
        and not (
            result.intent
            or result.same_contract
            or result.same_account
            or result.iban
            or result.account_position is not None
            or result.amount is not None
            or result.recipient_iban
            or result.latest
            or result.document_id
            or result.recipient_unp
            or re.fullmatch(r"(?:да|нет|ок|подтверждаю|отмена)[.!]?", command)
        )
    ):
        result.purpose = text.strip()
    try:
        result.date_from, result.date_to = _period(
            search_text, datetime.now(timezone(timedelta(hours=3))).date()
        )
    except ValueError:
        result.invalid_period = True
    return result


def recipient_words(text: str) -> set[str]:
    tags = {"ооо", "оао", "зао", "ип", "уп", "чуп", "тк", "тоо"}
    words = re.findall(r"[а-яёa-z0-9]+", text.casefold().replace("ё", "е"))
    return {
        re.sub(r"(?:ой|ою|[аеуыюя])$", "", word) if len(word) >= 4 else word
        for word in words
        if word not in tags
    }
