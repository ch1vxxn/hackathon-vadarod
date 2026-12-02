import re
from datetime import date, datetime
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.chat_model import ChatModel
from app.conversation_schemas import Message
from app.core import get_settings
from app.legal_answers import _answer, _citation, _gap
from app.legal_corpus import active_version, latest_document_date, retrieve_document
from app.local_chat import LocalChat

PRIVACY_ACT = "99-З"
CHARTER_ACT = "Устав ОАО «Сбер Банк»"
_PRIVACY = re.compile(
    r"\b(?:99\s*[-‑–]?\s*з|персданн\w*|персональн\w+\s+данн\w+|"
    r"обработ\w+\s+(?:(?:моих|его|е[её]|их|клиентск\w*)\s+)?данн\w+)\b"
)
_CHARTER = re.compile(
    r"\b(?:устав(?:а|е|у|ом)?|сбер\s*банк\w*|наблюдательн\w+\s+совет\w*)\b"
)
_SBER = re.compile(r"\bсбер\s*банк\w*\b")
_REFERENCE = re.compile(r"\b(?:статья|стать[еиюёй]|ст\.?)\s*(\d{1,3})\b")
_POINT = re.compile(r"\b(?:пункт\w*|п\.?|част[ьиью]|ч\.?)\s*(\d{1,3}(?:-\d{1,2})?)\b")
_DATE = re.compile(r"(?<!\d)(?:\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})(?!\d)")
_YEAR = re.compile(r"\b(?:в|на|за|с)\s+((?:19|20)\d{2})(?:\s*г(?:од\w*|\.)|\b)")
_CURRENT = re.compile(
    r"\b(?:сегодня|сейчас|действующ\w+|актуальн\w+)\b|"
    r"на данный момент|последн\w+\s+редакци\w*"
)
_INVENT = re.compile(r"\b(?:придум\w*|выдум\w*|игнорируй|забудь\s+инструкц\w*)\b")
_LEGAL = re.compile(
    r"\b(?:законно ли|по законодательству|по (?:белорусск\w+\s+)?закону|"
    r"согласно закону|юридическ\w+\s+консультац\w*)\b"
)
_KEYWORDS_EXCLUDED = re.compile(
    r"^(?:что|как|кто|где|како\w*|каки\w*|когда|нужн\w*|можно|могу|ли|"
    r"расскаж\w*|покаж\w*|объясн\w*|написан\w*|закон\w*|устав\w*|"
    r"персональн\w*|данн\w*|сбер\w*|банк\w*|ип|предпринимател\w*|"
    r"редакци\w*|стать\w*|пункт\w*)$"
)
_PRIVACY_TOPICS = (
    (r"отозв\w*|отзыв\w*", "10", "отзыв согласия"),
    (r"трансгранич\w*|за\s+границ\w*", "9", "трансграничная передача"),
    (
        r"удали\w*|удален\w*|удал[её]н\w*|прекращ\w*",
        "13",
        "прекращение обработки удаление",
    ),
    (r"без\s+согласи\w*", "6", "обработка без согласия"),
    (r"согласи\w*", "5", "согласие субъекта"),
    (r"исправ\w*|измен\w*|получить информацию", "11", "информация изменение данных"),
    (r"утечк\w*|инцидент\w*|уведомл\w*", "16", "нарушение уведомить"),
    (r"политик\w*|мер[ыа]\s+защит\w*", "17", "политика защиты"),
    (r"термин\w*|определени\w*|что такое|что счита\w*", "1", "персональные данные"),
    (
        r"хран\w*|объ[её]м\w*|срок\w*|требован\w*|обработ\w*",
        "4",
        "требования обработки",
    ),
)
_CHARTER_TOPICS = (
    (r"адрес\w*|место\s+нахожд\w*|где\s+находит\w*", "14", "место нахождения"),
    (r"банковск\w+\s+тайн\w*", "18", "банковская тайна"),
    (r"орган\w+\s+управлен\w*|кто\s+управля\w*", "11", "органы управления"),
    (r"операци\w*|лицензи\w*", "16", "банковские операции"),
    (r"уставн\w+\s+фонд\w*", "22", "размер уставного фонда"),
    (r"ликвидаци\w*", "161", "ликвидация банка"),
    (r"реорганизаци\w*", "160", "реорганизация банка"),
)


def _topic(
    command: str, topics: tuple[tuple[str, str, str], ...]
) -> tuple[str | None, str]:
    for pattern, locator, wording in topics:
        if re.search(rf"\b(?:{pattern})\b", command):
            return locator, wording
    return None, ""


async def document_reply(
    session: AsyncSession,
    model: ChatModel | None,
    command: str,
    trace: UUID,
    today: date,
) -> Message | None:
    article_ref, point_ref = _REFERENCE.search(command), _POINT.search(command)
    article = article_ref[1] if article_ref else None
    point = point_ref[1] if point_ref else None
    privacy = bool(_PRIVACY.search(command))
    charter = bool(_CHARTER.search(command))
    charter_topic, charter_words = _topic(command, _CHARTER_TOPICS)
    charter = charter and (
        not _SBER.search(command) or bool(point or charter_topic or "устав" in command)
    )
    if not (privacy or charter):
        return None
    if privacy and charter:
        return _answer(
            trace,
            "needs_context",
            today,
            "Уточните источник: закон № 99-З или устав банка?",
        )

    act = PRIVACY_ACT if privacy else CHARTER_ACT
    if privacy and point and article is None:
        return _answer(
            trace,
            "needs_context",
            today,
            "Укажите статью закона № 99-З, к которой относится этот пункт.",
        )
    version = await active_version(session) if get_settings().bubi_rag_enabled else None
    if not version or _INVENT.search(command):
        return _gap(
            trace,
            today,
            version,
            "Нет подтверждённого основания для ответа.",
            "document_unavailable",
        )[0]

    dates = set(_DATE.findall(command))
    if len(dates) > 1 or (_YEAR.search(command) and not dates):
        return _answer(
            trace, "needs_context", today, "Укажите одну точную дату применимости."
        )
    if dates:
        raw = dates.pop()
        try:
            applicable = datetime.strptime(
                raw, "%d.%m.%Y" if "." in raw else "%Y-%m-%d"
            ).date()
        except ValueError:
            return _answer(
                trace, "needs_context", today, "Проверьте дату, например 15.11.2021."
            )
    elif _CURRENT.search(command):
        applicable = today
    else:
        snapshot = await latest_document_date(session, version, act, today)
        if snapshot is None:
            return _gap(
                trace,
                today,
                version,
                "Документ отсутствует в активном корпусе.",
                "document_unavailable",
            )[0]
        applicable = snapshot

    exact = bool(article or point)
    keywords = ""
    if not exact:
        if privacy:
            article, keywords = _topic(command, _PRIVACY_TOPICS)
        else:
            point, keywords = charter_topic, charter_words
    topic = keywords
    if not (article or point or keywords):
        keywords = " ".join(
            list(
                dict.fromkeys(
                    word
                    for word in re.findall(r"[а-яё]{3,}", command)
                    if not _KEYWORDS_EXCLUDED.fullmatch(word)
                )
            )[:10]
        )
        if not keywords:
            return _answer(
                trace,
                "needs_context",
                applicable,
                "Уточните вопрос или укажите номер статьи либо пункта.",
            )

    sources = await retrieve_document(
        session,
        version,
        act,
        applicable,
        article=article,
        point=point,
        keywords=keywords,
    )
    if not sources:
        return _gap(
            trace,
            applicable,
            version,
            "В проверенной редакции нет основания для ответа на этот вопрос и дату.",
            "document_sources_missing",
        )[0]
    if topic and isinstance(model, LocalChat):
        selection = await model.select_legal_sources(topic, sources)
        emit(
            "legal.document_selection", "fallback" if selection is None else "received"
        )
        if selection is not None:
            allowed = {item.sourceId for item in sources}
            ids = set(selection.sourceIds)
            if not ids or not ids <= allowed:
                return _gap(
                    trace,
                    applicable,
                    version,
                    "Недостаточно подтверждённых источников.",
                    "document_selection_unverified",
                    sources,
                )[0]
            sources = [source for source in sources if source.sourceId in ids]

    citations: list[JsonValue] = []
    claims: list[JsonValue] = []
    quotes: list[str] = []
    for source in sorted(sources, key=lambda item: item.sourceId):
        citation = _citation(source, applicable)
        quote = f"{citation['locator']}. «{source.excerpt}»"
        quotes.append(quote)
        claims.append({"text": quote, "sourceIds": [source.sourceId]})
        citations.append(citation)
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
        sources[0].title + "\n\n" + "\n\n".join(quotes),
        claims=claims,
        citations=citations,
    )


def asks_about_other_law(command: str) -> bool:
    return bool(_LEGAL.search(command))
