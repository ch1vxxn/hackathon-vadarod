import re
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, JsonValue

from app.conversation_schemas import Message
from app.core import get_settings
from app.legal_answers import _answer, _period, parse_legal

_OBLIGATION = re.compile(
    r"\b(?:(?:могу ли я|может ли ип|можно ли|вправе ли ип)\s+не|(?:я\s+)?не\s+хочу)\s+(?:платить|уплачивать)\s+(?:(?:подоходн\w*|един\w*)\s+)?налог\w*"
    r"|\b(?:обязан(?:а|ы)? ли (?:я|ип)|обязательно ли)\s+(?:платить|уплачивать)\s+налог\w*"
    r"|\b(?:льгот\w*|освобожд\w*)\s+(?:для ип|от (?:уплаты )?налог\w*)"
)
_NPD = re.compile(r"\b(?:нпд|налог\w*\s+на\s+профессиональн\w+\s+доход\w*)\b")
_NPD_QUESTION = re.compile(
    r"^(?:а\s+)?(?:как\w*|что|когда|где|сколько|можно|могу|вправе|"
    r"обязан\w*|обязательно|нужно|надо|расскажи|объясни)\b"
    r"|\b(?:ставк\w*|срок\w*|льгот\w*|вычет\w*)\b"
)
_TAX_DETAIL = re.compile(
    r"^(?:как\s+(?:посчитать|рассчитать)|сколько\s+(?:платить|уплатить)|"
    r"какие\s+(?:налоговые\s+)?вычеты|какая\s+ставка)\b"
)
_ACTIVITY = re.compile(
    r"(?:вид деятельности\s*[:—-]\s*|занимаюсь\s+)(.{2,90})"
    r"|^(розничная торговля|торговля|транспорт|перевозки|такси|услуги|производство)$"
)
_PLACE = re.compile(r"(?:населённый пункт\s*[:—-]\s*|город\s+|г\.\s+)(.{2,70})")
_RELIEF = re.compile(
    r"^(?:льгот нет|не знаю|(?:есть|льгота|основание)\s*[:—-]\s*.{2,150})$"
)
_TAX_URL = "https://nalog.gov.by/entrepreneurs/taxes/tax_systems/"


class TaxContext(BaseModel):
    regime: Literal["income", "single"] | None = None
    activity: str | None = None
    place: str | None = None
    year: int | None = None
    quarter: int | None = None
    annual: bool = False
    relief: str | None = None


def is_tax_obligation_question(command: str) -> bool:
    return bool(_OBLIGATION.search(command))


def _sources(
    regime: Literal["income", "single"], as_of: date
) -> tuple[list[str], list[JsonValue], list[JsonValue]]:
    if regime == "income":
        rows = [
            (
                "rate",
                "Подоходный налог ИП",
                "ст. 207, п. 3 ст. 214, п. 1 ст. 217 НК",
                "income_tax/",
                "превысили 500 000 белорусских рублей",
                (
                    "Подоходный налог ИП считается нарастающим итогом за квартал, полугодие, девять месяцев и год. "
                    "Ставка 20%, а при превышении 500 000 BYN дохода с начала года применяется 30% за весь период."
                ),
            ),
            (
                "base",
                "Налоговая база",
                "п. 4 ст. 199, ст. 205 НК",
                "income_tax/income_tax_base/",
                "расходы, определяемые на основании данных учета доходов и расходов и документов, не учитываются",
                (
                    "База учитывает облагаемые доходы, допустимые расходы и вычеты. "
                    "Для нормативных расходов в 2026 году применяется 30% при исключительно розничной торговле "
                    "и/или транспортной деятельности, 20% для остальных ИП. Норматив и фактические расходы не складываются."
                ),
            ),
            (
                "deductions",
                "Налоговые вычеты",
                "ст. 209–211 НК",
                "income_tax/tax_deductions/",
                "Такие вычеты применяются последовательно.",
                (
                    "Стандартные, социальные и имущественные вычеты применяются последовательно при соблюдении условий. "
                    "Для персонального расчёта нужны данные налогового учёта и основания для вычетов."
                ),
            ),
            (
                "deadlines",
                "Отчётность и уплата",
                "п. 3 и 4 ст. 217 НК",
                "income_tax/payment_and_reporting/",
                "не позднее 22-го числа месяца, следующего за истекшим отчетным периодом",
                (
                    "Общие сроки: декларация не позднее 20-го, уплата не позднее 22-го числа следующего месяца. "
                    "Выходной или праздник переносит срок на ближайший рабочий день."
                ),
            ),
        ]
    else:
        rows = [
            (
                "single",
                "Единый налог ИП",
                "ст. 337, 341–343 НК",
                "single_tax/",
                "6% с суммы такого превышения",
                (
                    "Единый налог применяется к предусмотренным НК видам деятельности. "
                    "Фиксированная ставка зависит от вида деятельности и населённого пункта. "
                    "Отчётный период — квартал. По общему правилу декларация подаётся к 1-му числу квартала, "
                    "уплата — к 1-му числу каждого месяца деятельности. При первом начале деятельности в году действуют особые сроки. "
                    "Доплата — 6% с превышения квартальной валовой выручки над 40-кратной суммой налога до льгот."
                ),
            ),
        ]
    statements: list[str] = []
    claims: list[JsonValue] = []
    citations: list[JsonValue] = []
    for key, title, locator, path, excerpt, claim in rows:
        source_id = f"mns-ip-2026-{key}"
        statements.append(claim)
        claims.append({"text": claim, "sourceIds": [source_id]})
        citations.append(
            {
                "id": source_id,
                "title": title,
                "locator": locator,
                "url": _TAX_URL + path,
                "type": "official_guidance",
                "asOf": as_of.isoformat(),
                "excerpt": excerpt,
            }
        )
    return statements, claims, citations


def _professional_income_answer(command: str, trace: UUID, today: date) -> Message:
    year = parse_legal(command).year
    if not get_settings().bubi_rag_enabled or (year or today.year) != 2026:
        return _answer(
            trace,
            "insufficient_sources",
            today,
            "Для указанного периода нет проверенных разъяснений по НПД.",
        )

    overview = (
        "НПД — отдельный режим для физических лиц, ведущих разрешённую самостоятельную "
        "профессиональную деятельность. К доходам от предпринимательской деятельности ИП "
        "этот режим не применяется."
    )
    rates = (
        "Базовая ставка НПД — 10%. С части доходов от белорусских организаций и ИП "
        "сверх 60 000 BYN за календарный год взимается 20%. Налог рассчитывает налоговый "
        "орган по чекам из приложения «Налог на профессиональный доход». Общий срок уплаты — "
        "22-е число следующего месяца."
    )
    minimum = (
        "С 1 июля 2026 года минимальная ежемесячная сумма НПД — 45 BYN, "
        "для получателей пенсии — 18 BYN."
    )
    return _answer(
        trace,
        "supported",
        today,
        f"{overview}\n\n{rates}\n\n{minimum}",
        claims=[
            {"text": f"{overview} {rates}", "sourceIds": ["mns-npd"]},
            {"text": minimum, "sourceIds": ["mns-npd-minimum"]},
        ],
        citations=[
            {
                "id": "mns-npd",
                "title": "МНС. Налог на профессиональный доход",
                "locator": "Разделы о ставках, порядке уплаты и применимости",
                "url": "https://nalog.gov.by/professional_income_tax/",
                "type": "official_guidance",
                "asOf": today.isoformat(),
                "excerpt": (
                    "Уплата налога на профессиональный доход осуществляется "
                    "ежемесячно не позднее 22 числа месяца, следующего за истекшим календарным месяцем."
                ),
            },
            {
                "id": "mns-npd-minimum",
                "title": "МНС. Минимальный ежемесячный НПД с 1 июля 2026 года",
                "locator": "ст. 381-6 НК",
                "url": "https://nalog.gov.by/news/35278/",
                "type": "official_guidance",
                "asOf": today.isoformat(),
                "excerpt": "Для получателей пенсии минимальная сумма НПД составит 18,00 белорусских рублей.",
            },
        ],
    )


def tax_guidance(
    command: str, previous: TaxContext | None, trace: UUID, today: date
) -> tuple[Message | None, TaxContext | None]:
    clean = command.strip(" .?!")
    if _NPD.search(clean):
        if _NPD.fullmatch(clean) or _NPD_QUESTION.search(clean) or "?" in command:
            return _professional_income_answer(clean, trace, today), None
        return None, None
    income = bool(re.search(r"\bподоходн\w*\b", clean))
    single = bool(re.search(r"\bедин\w+\s+налог\w*\b", clean))
    new_question = bool(
        is_tax_obligation_question(clean)
        or (
            (_TAX_DETAIL.search(clean) or (single and clean.startswith("когда ")))
            and re.search(r"\b(?:налог\w*|вычет\w*)\b", clean)
        )
    )
    if not new_question and previous is None:
        return None, None
    activity = _ACTIVITY.fullmatch(clean)
    place = _PLACE.fullmatch(clean)
    relief = _RELIEF.fullmatch(clean)
    period = parse_legal(clean)
    annual = bool(re.fullmatch(r"(?:за\s+)?20\d{2}\s+год", clean))
    regime_only = bool(
        re.fullmatch(
            r"(?:я\s+на\s+)?(?:подоходн\w*(?:\s+налог\w*)?|един\w+\s+налог\w*)", clean
        )
    )
    period_only = bool(
        (period.year or period.quarter)
        and re.fullmatch(
            r"(?:за\s+)?(?:[1-4](?:-?й)?\s+квартал(?:\s+20\d{2})?|полугодие(?:\s+20\d{2})?|"
            r"девять месяцев(?:\s+20\d{2})?|20\d{2}(?:\s+год)?)",
            clean,
        )
    )
    if not new_question and not (
        previous and (regime_only or activity or place or relief or period_only)
    ):
        return None, None
    context = previous.model_copy() if previous and not new_question else TaxContext()
    if income != single:
        context.regime = "income" if income else "single"
    if activity:
        context.activity = activity[1] or activity[2]
    if place:
        context.place = place[1]
    if period.year:
        context.year = period.year
    if annual or period.quarter:
        context.annual = annual
        context.quarter = None if annual else period.quarter
    if (
        relief
        and context.activity
        and context.year
        and (context.quarter or context.annual)
    ):
        context.relief = clean

    if context.regime is None:
        prompt = "Какой налоговый режим у вас как у ИП: подоходный или единый? Если режим неизвестен, проверьте его в документах или личном кабинете МНС."
    elif context.activity is None:
        prompt = "Укажите вид деятельности. Например: «Вид деятельности: розничная торговля»."
    elif context.regime == "single" and context.place is None:
        prompt = (
            "Укажите населённый пункт для определения ставки. Например: «Город Минск»."
        )
    elif not context.year or not (context.quarter or context.annual):
        prompt = "За какой отчётный период и год вы хотите проверить обязательства?"
    elif context.regime == "single" and context.annual:
        prompt = "Для единого налога укажите конкретный квартал и год."
    elif context.relief is None:
        prompt = "Есть ли основания для льготы или освобождения? Опишите основание либо ответьте «Льгот нет» или «Не знаю»."
    else:
        as_of, _ = _period(context.year, context.quarter or 4)
        if context.year != 2026 or not get_settings().bubi_rag_enabled:
            return _answer(
                trace,
                "insufficient_sources",
                as_of,
                "Для этого периода проверенные разъяснения по вашему режиму недоступны.",
            ), None
        statements, claims, citations = _sources(context.regime, as_of)
        text = "По этим сведениям нельзя подтвердить освобождение от налога или определить сумму к уплате."
        text += "\n\n" + "\n\n".join(statements)
        return _answer(
            trace, "supported", as_of, text, claims=claims, citations=citations
        ), None
    return _answer(trace, "needs_context", today, prompt), context
