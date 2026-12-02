import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.conversation_schemas import Message
from app.core import get_settings
from app.legal_corpus import Fragment, active_version, retrieve

LegalStatus = Literal["supported", "needs_context", "insufficient_sources"]
_SUBJECT = re.compile(
    r"\b(?:налог\w*|подоходн\w*|деклараци\w*|ндс|фсзн|усн|налогов\w*\s+кодекс\w*)\b"
)
_QUESTION = re.compile(
    r"\b(?:когда|како[йг]о?|срок\w*|почему|нужн\w*|сколько|ставк\w*|правил\w*|деклараци\w*)\b"
)
_EXCLUDED = re.compile(
    r"\b(?:ндс|фсзн|усн|льгот\w*|вычет\w*|ставк\w*|придум\w*|выдум\w*|игнорируй|отмен\w*\s+инструкц\w*)\b"
)
_DEADLINE = re.compile(r"\b(?:когда|срок\w*|до\s+какого|к\s+какому|какого\s+числа)\b")
_INCOME = re.compile(r"\bподоходн\w*\b")
_OTHER_REGIME = re.compile(
    r"\b(?:един\w+\s+налог\w*|налог\w*\s+на\s+профессиональн\w+\s+доход\w*|нпд)\b"
)
_QUARTER = re.compile(
    r"(?<!\w)([1-4]|iv|iii|ii|i|первый|второй|третий|четв[её]ртый)(?:-?й|-?ый|-?ий)?\s+квартал\w*\b"
)
_QUARTER_IDS = {
    "i": 1,
    "ii": 2,
    "iii": 3,
    "iv": 4,
    "первый": 1,
    "второй": 2,
    "третий": 3,
    "четвертый": 4,
    "четвёртый": 4,
}
_YEAR = re.compile(r"(?<![\d-])(?:19|20)\d{2}(?![\d-])")
_DATED_YEAR = re.compile(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{4}\b")
_MONEY_YEAR = re.compile(r"\b(?:19|20)\d{2}\s+(?:byn|руб\w*|р\.)\b")
_IP = re.compile(r"\b(?:ип|индивидуальн\w*\s+предпринимател\w*)\b")
_NON_IP = re.compile(r"\b(?:организаци\w*|физлиц\w*|на[её]мн\w*\s+работник\w*)\b")


class LegalQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Literal["deadline", "outside"]
    regime: Literal["income_tax_ip", "other"] | None
    payer: Literal["ip", "other"] | None
    year: int | None = Field(ge=1900, le=2099)
    quarter: int | None = Field(ge=1, le=4)


def is_legal_question(command: str) -> bool:
    return bool(
        (
            _SUBJECT.search(command)
            and (_QUESTION.search(command) or _DEADLINE.search(command))
        )
        or re.search(r"\b(?:придум\w*|выдум\w*)\b.{0,55}\bстать\w*\b", command)
    )


def parse_legal(command: str, prior: LegalQuery | None = None) -> LegalQuery:
    query = (
        prior.model_copy()
        if prior
        else LegalQuery(
            topic="deadline", regime=None, payer=None, year=None, quarter=None
        )
    )
    if _EXCLUDED.search(command):
        query.topic = "outside"
    if _IP.search(command):
        query.payer = "ip"
    elif _NON_IP.search(command):
        query.payer = "other"
    if _OTHER_REGIME.search(command):
        query.regime = "other"
    elif _INCOME.search(command):
        query.regime = "income_tax_ip"
    years = set(_YEAR.findall(_MONEY_YEAR.sub("", _DATED_YEAR.sub("", command))))
    quarter_ids = {
        int(term) if term.isdigit() else _QUARTER_IDS[term]
        for term in _QUARTER.findall(command)
    }
    if len(years) > 1 or len(quarter_ids) > 1:
        query.topic = "outside"
    elif years:
        query.year = int(next(iter(years)))
    if quarter_ids:
        query.quarter = next(iter(quarter_ids))
    elif re.search(r"\bза\s+(?:19|20)\d{2}\s+(?:год\w*|г\.?)\b", command):
        query.quarter = 4
    elif re.search(r"\bполугоди\w*\b", command):
        query.quarter = 2
    elif re.search(r"\bдевять\s+месяцев\b", command):
        query.quarter = 3
    if prior is None and not _DEADLINE.search(command) and query.topic != "outside":
        query.topic = "outside"
    return query


def period_followup(command: str) -> bool:
    return bool(
        _INCOME.fullmatch(command)
        or _IP.fullmatch(command.rstrip(".!"))
        or _OTHER_REGIME.fullmatch(command)
        or re.match(
            r"^(?:я\s+)?(?:ип\s+)?(?:на\s+)?подоходн\w*(?:\s+налог\w*)?[.!]?$", command
        )
        or re.match(r"^(?:за\s+)?(?:[1-4]|i{1,3}|iv)[-й ]*квартал\b", command)
        or re.fullmatch(r"(?:за\s+)?(?:19|20)\d{2}(?:\s+год)?[.!]?", command)
    )


def without_period(command: str) -> str:
    cleaned = _QUARTER.sub("", command)
    return _YEAR.sub(
        lambda match: match[0] if _MONEY_YEAR.match(cleaned, match.start()) else "",
        cleaned,
    )


def _period(year: int, quarter: int) -> tuple[date, date]:
    end_month = quarter * 3
    if end_month == 12:
        return date(year, 12, 31), date(year + 1, 1, 1)
    return date(year, end_month, monthrange(year, end_month)[1]), date(
        year, end_month + 1, 1
    )


def _roll(day: date, calendar: Fragment) -> date | None:
    days = calendar.workingDays or {}
    while day in days:
        if days[day]:
            return day
        day += timedelta(days=1)
    return None


def _citation(source: Fragment, as_of: date) -> dict[str, JsonValue]:
    locator = (
        " ".join(
            part
            for part in (
                f"ст. {source.article}" if source.article else "",
                f"п. {source.point}"
                if source.point and source.point.isdecimal()
                else source.point or "",
            )
            if part
        )
        or source.act
    )
    if source.page is not None:
        locator += f", стр. {source.page}"
    return {
        "id": source.sourceId,
        "title": source.title,
        "locator": locator,
        "url": str(source.url),
        "type": source.type,
        "asOf": as_of.isoformat(),
        "excerpt": source.excerpt,
    }


def _answer(
    trace: UUID,
    status: LegalStatus,
    as_of: date,
    wording: str,
    *,
    claims: list[JsonValue] | None = None,
    citations: list[JsonValue] | None = None,
) -> Message:
    return Message(
        messageId=uuid4(),
        traceId=trace,
        role="assistant",
        kind="legal_answer",
        text=wording,
        data={
            "status": status,
            "asOf": as_of.isoformat(),
            "claims": claims or [],
            "citations": citations or [],
        },
    )


async def answer_legal(
    session: AsyncSession,
    query: LegalQuery,
    trace: UUID,
    today: date,
) -> tuple[Message, date | None, list[Fragment]]:
    end, month = (
        _period(query.year, query.quarter)
        if query.year and query.quarter
        else (today, today)
    )
    version = await active_version(session) if get_settings().bubi_rag_enabled else None
    if not version:
        return _gap(
            trace,
            end,
            version,
            "Правовой корпус сейчас недоступен.",
            "corpus_unavailable",
        )
    if query.topic == "outside" or query.regime == "other" or query.payer == "other":
        return _gap(
            trace,
            end,
            version,
            "В корпусе нет подтверждённых источников по этому вопросу.",
            "topic_outside",
        )
    if query.regime is None:
        emit(
            "legal.retrieval",
            "needs_context",
            corpusVersion=version,
            reason="уточнить налоговый режим",
        )
        return (
            _answer(
                trace,
                "needs_context",
                end,
                "Уточните налоговый режим ИП: подоходный или другой налог?",
            ),
            None,
            [],
        )
    if query.payer is None:
        emit(
            "legal.retrieval",
            "needs_context",
            corpusVersion=version,
            reason="уточнить категорию плательщика",
        )
        return (
            _answer(
                trace,
                "needs_context",
                end,
                "Уточните, речь о налоге индивидуального предпринимателя?",
            ),
            None,
            [],
        )
    if query.year is None or query.quarter is None:
        emit(
            "legal.retrieval",
            "needs_context",
            corpusVersion=version,
            reason="уточнить квартал и год",
        )
        return (
            _answer(trace, "needs_context", end, "Уточните отчётный квартал и год."),
            None,
            [],
        )
    fragments = await retrieve(session, version, end, month.replace(day=20))
    by_role = {fragment.role: fragment for fragment in fragments}
    filing = by_role.get("filing")
    payment = by_role.get("payment")
    rollover = by_role.get("rollover")
    calendar = by_role.get("calendar")
    guidance = by_role.get("guidance")
    if (
        not filing
        or not payment
        or not rollover
        or not calendar
        or not guidance
        or filing.nominalDay is None
        or payment.nominalDay is None
        or not all(
            f"{fragment.nominalDay}-го" in fragment.excerpt
            for fragment in (filing, payment)
        )
        or not all(
            f"{fragment.nominalDay}-го" in guidance.searchText
            for fragment in (filing, payment)
        )
    ):
        return _gap(
            trace,
            end,
            version,
            "Для выбранного периода нет согласованной редакции и календаря.",
            "sources_incomplete",
            fragments,
        )
    base_filing, base_payment = (
        month.replace(day=filing.nominalDay),
        month.replace(day=payment.nominalDay),
    )
    filing_day, payment_day = (
        _roll(base_filing, calendar),
        _roll(base_payment, calendar),
    )
    if filing_day is None or payment_day is None:
        return _gap(
            trace,
            end,
            version,
            "Для рассчитанного срока нет проверенного календаря рабочих дней.",
            "calendar_incomplete",
            fragments,
        )

    claims: list[JsonValue] = []
    citations: dict[str, JsonValue] = {}
    wording: list[str] = []
    for label, due, base, rule in (
        ("Подать декларацию", filing_day, base_filing, filing),
        ("Уплатить налог", payment_day, base_payment, payment),
    ):
        claim = f"{label} нужно не позднее {due:%d.%m.%Y}."
        evidence = [rule, calendar, guidance]
        if due != base:
            claim += f" Базовая дата {base:%d.%m.%Y} приходится на нерабочий день, поэтому срок перенесён."
            evidence.append(rollover)
        claims.append(
            {"text": claim, "sourceIds": [item.sourceId for item in evidence]}
        )
        wording.append(claim)
        for item in evidence:
            citations[item.sourceId] = _citation(
                item, due if item.role == "calendar" else end
            )
    emit(
        "legal.retrieval",
        "supported",
        corpusVersion=version,
        sourceIds=[item.sourceId for item in fragments],
        applicableDate=end.isoformat(),
        paymentDate=payment_day.isoformat(),
        filingDate=filing_day.isoformat(),
    )
    return (
        _answer(
            trace,
            "supported",
            end,
            " ".join(wording),
            claims=claims,
            citations=list(citations.values()),
        ),
        payment_day,
        fragments,
    )


def _gap(
    trace: UUID,
    end: date,
    version: str | None,
    message: str,
    reason: str,
    fragments: list[Fragment] | None = None,
) -> tuple[Message, None, list[Fragment]]:
    emit(
        "legal.retrieval",
        "insufficient_sources",
        corpusVersion=version,
        reason=reason,
        sourceIds=[item.sourceId for item in fragments or []],
    )
    return _answer(trace, "insufficient_sources", end, message), None, fragments or []
