import re
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.conversation_schemas import Message
from app.core import get_settings
from app.legal_answers import _answer, _citation, _gap
from app.legal_corpus import IpTopic, active_version, retrieve_ip_rules
from app.legal_tax import is_tax_obligation_question
from app.models import Conversation, ConversationTurn

_SOURCE_QUESTION = re.compile(
    r"^(?:а\s+)?(?:согласно какому|по какому|на основании какого)\s+"
    r"(?:положению|закону|документу|акту)|"
    r"^(?:а\s+)?(?:какая статья|где это прописано|ссылку на (?:закон|норму))\b"
)
_TAX_OBLIGATION = re.compile(
    r"\b(?:могу ли я|может ли ип|можно ли|вправе ли ип)\s+не\s+(?:платить|уплачивать)\s+налог(?:и)?\b"
    r"|\b(?:обязан(?:а|ы)? ли (?:я|ип)|обязательно ли)\s+"
    r"(?:платить|уплачивать)\s+налог(?:и)?\b"
    r"|^(?:какие\s+)?обязанности\s+(?:плательщика|налогоплательщика|ип по налогам)[?!.\s]*$"
)
_TAX_SUBJECT = re.compile(r"\bналог\w*\b")
_NONPAYMENT = r"не\s+(?:заплач\w*|уплач\w*|уплат\w*|плат\w*|оплач\w*)"
_CONSEQUENCES = r"что\s+будет|чем\s+грозит|какие\s+последствия|будут\s+ли\s+пени"
_NONPAYMENT_QUESTION = re.compile(
    rf"\b(?:{_CONSEQUENCES})\b.*\b(?:{_NONPAYMENT}|неуплат\w*|просроч\w*)\b"
)
_NONPAYMENT_FOLLOWUP = re.compile(
    rf"^(?:а\s+)?(?:(?:{_CONSEQUENCES})\s*,?\s+)?если\s+"
    rf"(?:я\s+)?{_NONPAYMENT}[?!.\s]*$"
)
_TAX_CLARIFICATION = re.compile(
    r"^(?:про\s+|о\s+)?(?:(?:един\w+|подоходн\w+)\s+)?налог\w*[?!.\s]*$"
)
_QUESTION = re.compile(
    r"\b(?:как|можно ли|может ли|нуж\w* ли|обязан\w* ли|како\w*|каки\w*|срок\w*|когда|сколько)\b"
)
_IP_NAME = r"(?:ип|индивидуальн\w+\s+предпринимател\w*)"
_TOPICS: tuple[tuple[IpTopic, str], ...] = (
    ("closure", rf"(?:закры\w*|ликвидац\w*)\s+{_IP_NAME}|прекращ\w+\s+деятельност\w*"),
    (
        "registration",
        rf"(?:откры\w*|зарегистр\w*|регистраци\w*)\s+(?:в качестве\s+)?{_IP_NAME}",
    ),
    (
        "allowed_activity",
        r"(?:вид\w*\s+деятельност\w*|разреш[её]н\w+\s+деятельност\w*)",
    ),
    ("social_contributions", r"фсзн|страхов\w+\s+взнос\w*"),
    ("employment", r"(?:наня\w*|нанима\w*|найм\w*|нанимател\w*)"),
    ("cash_register", r"касс\w*|маркиров\w*"),
    ("accounting", r"книг\w+\s+уч[её]т\w*|уч[её]т\w*\s+доход\w*"),
    (
        "tax_regime",
        r"налогов\w+\s+режим\w*|систем\w+\s+налогообложен\w*|един\w+\s+налог\w*",
    ),
)
_IP = re.compile(rf"\b{_IP_NAME}\b")
_DATE = re.compile(r"(?<!\d)(?:\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})(?!\d)")
_YEAR = re.compile(r"\b(?:на|в|за|до|после|с)\s+(?:19|20)\d{2}\b")


def _topic(command: str) -> IpTopic | None:
    if _TAX_OBLIGATION.search(command):
        return "tax_obligation"
    if not (_IP.search(command) and _QUESTION.search(command)):
        return None
    return next(
        (
            topic
            for topic, pattern in _TOPICS
            if re.search(rf"\b(?:{pattern})\b", command)
        ),
        None,
    )


async def _last_turn(
    session: AsyncSession, conversation: Conversation
) -> ConversationTurn | None:
    return await session.scalar(
        select(ConversationTurn)
        .where(ConversationTurn.conversation_id == conversation.id)
        .order_by(ConversationTurn.id.desc())
        .limit(1)
    )


async def tax_nonpayment_reply(
    session: AsyncSession,
    conversation: Conversation,
    command: str,
    trace: UUID,
    today: date,
) -> Message | None:
    if _NONPAYMENT_QUESTION.search(command) and _TAX_SUBJECT.search(command):
        return await _ip_topic_reply(session, "tax_nonpayment", command, trace, today)
    followup = _NONPAYMENT_FOLLOWUP.fullmatch(command)
    if not followup and not _TAX_CLARIFICATION.fullmatch(command):
        return None

    last = await _last_turn(session, conversation)
    if last:
        previous = last.user_message["text"].casefold().strip()
        legal_answer = last.assistant_message.get("kind") == "legal_answer"
        if followup and (
            is_tax_obligation_question(previous)
            or (legal_answer and _TAX_SUBJECT.search(previous))
        ):
            return await _ip_topic_reply(
                session, "tax_nonpayment", command, trace, today
            )
        if (
            not followup
            and _NONPAYMENT_FOLLOWUP.fullmatch(previous)
            and legal_answer
            and last.assistant_message["data"].get("status") == "needs_context"
        ):
            return await _ip_topic_reply(
                session, "tax_nonpayment", command, trace, today
            )
    if not followup:
        return None
    return _answer(
        trace,
        "needs_context",
        today,
        "О каком обязательстве речь: о налоге или о другом платеже?",
    )


async def ip_legal_reply(
    session: AsyncSession,
    conversation: Conversation,
    command: str,
    trace: UUID,
    today: date,
) -> Message | None:
    topic = _topic(command)
    if _SOURCE_QUESTION.search(command):
        last = await _last_turn(session, conversation)
        if last:
            command = last.user_message["text"].casefold().strip()
            topic = _topic(command)
            if topic is None and is_tax_obligation_question(command):
                topic = "tax_obligation"
            if last.assistant_message.get("kind") == "legal_answer":
                previous = last.assistant_message["data"]
                if previous.get("citations") and get_settings().bubi_rag_enabled:
                    return _answer(
                        trace,
                        "supported",
                        date.fromisoformat(previous["asOf"]),
                        "Правовые основания предыдущего ответа.",
                        claims=previous["claims"],
                        citations=previous["citations"],
                    )
        if topic is None:
            return _answer(
                trace,
                "needs_context",
                today,
                "Уточните, для какого вопроса об ИП нужна ссылка на норму.",
            )
    if topic is None:
        return None

    return await _ip_topic_reply(session, topic, command, trace, today)


async def _ip_topic_reply(
    session: AsyncSession, topic: IpTopic, command: str, trace: UUID, today: date
) -> Message:

    dates = set(_DATE.findall(command))
    if len(dates) > 1 or (not dates and _YEAR.search(command)):
        return _answer(
            trace, "needs_context", today, "Укажите одну точную дату действия нормы."
        )
    applicable = today
    if dates:
        raw = dates.pop()
        try:
            applicable = datetime.strptime(
                raw, "%d.%m.%Y" if "." in raw else "%Y-%m-%d"
            ).date()
        except ValueError:
            return _answer(trace, "needs_context", today, "Проверьте указанную дату.")

    version = await active_version(session) if get_settings().bubi_rag_enabled else None
    sources = (
        await retrieve_ip_rules(session, version, topic, applicable) if version else []
    )
    if not sources:
        return _gap(
            trace,
            applicable,
            version,
            "В правовой базе нет проверенной нормы Pravo.by по этому вопросу.",
            "ip_sources_missing",
        )[0]
    citations = [_citation(source, applicable) for source in sources]
    claims = [
        {"text": source.excerpt, "sourceIds": [source.sourceId]} for source in sources
    ]
    emit(
        "legal.retrieval",
        "supported",
        corpusVersion=version,
        sourceIds=[source.sourceId for source in sources],
        applicableDate=applicable.isoformat(),
    )
    return _answer(
        trace,
        "supported",
        applicable,
        "\n\n".join(source.excerpt for source in sources),
        claims=claims,
        citations=citations,
    )
