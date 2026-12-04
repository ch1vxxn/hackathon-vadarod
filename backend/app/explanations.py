from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.conversation_schemas import Message
from app.errors import ApiError
from app.models import ConversationTurn, TraceEvent

BANK_NAMES = {
    "documents": "историю исполненных поручений",
    "counterparties": "справочник контрагентов",
    "accounts": "счета клиента",
    "balance": "остаток по счёту",
    "create": "создание поручения",
    "patch": "заполнение реквизитов",
    "sign": "подписание и обработку поручения",
}


def snapshot(message: Message) -> None:
    data = message.data
    facts: dict[str, JsonValue] = {"kind": message.kind}
    if "code" in data:
        facts["code"] = data["code"]
    if message.kind == "forecast":
        _forecast_facts(data, facts)
    elif message.kind == "draft":
        for key in ("draftId", "amount", "currency", "availableBalance", "commission"):
            facts[key] = data.get(key)
        facts["draftVersion"] = data.get("version")
        if data.get("sourceDocumentId") is not None:
            facts["sourceIds"] = [f"document:{data['sourceDocumentId']}"]
    elif message.kind == "search_result" and isinstance(
        items := data.get("items"), list
    ):
        facts["items"] = [
            {
                key: item.get(key)
                for key in ("documentId", "date", "amount", "currency", "status")
            }
            for item in items
            if isinstance(item, dict)
        ]
        facts["sourceIds"] = [
            f"document:{item['documentId']}" for item in items if isinstance(item, dict)
        ]
    elif message.kind == "clarification":
        facts["missing"] = data.get("missing", [])
        facts["reason"] = data.get("reason")
        if data.get("deficit") is not None:
            facts["deficit"] = data["deficit"]
    elif message.kind == "legal_answer":
        facts["status"] = data.get("status")
        facts["asOf"] = data.get("asOf")
        if isinstance(forecast := data.get("forecast"), dict):
            _forecast_facts(forecast, facts)
    emit("response", message.kind, call_id=None, **facts)


def _forecast_facts(data: dict[str, JsonValue], facts: dict[str, JsonValue]) -> None:
    for key in (
        "asOf",
        "until",
        "currency",
        "balance",
        "remaining",
        "commission",
        "firstDeficit",
        "unknownExpenses",
        "assumptions",
    ):
        facts[key] = data.get(key)
    if isinstance(items := data.get("items"), list):
        facts["expenses"] = [
            {key: item.get(key) for key in ("date", "amount", "source", "estimated")}
            for item in items
            if isinstance(item, dict)
        ]
        facts["sourceIds"] = [
            f"balance:{data.get('balance')}",
            *[str(item["source"]) for item in items if isinstance(item, dict)],
        ]


def _display_date(value: JsonValue) -> str | None:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value).strftime("%d.%m.%Y")
        except ValueError:
            pass
    return None


def _describe(row: TraceEvent) -> str | None:
    facts = row.facts
    if row.step.startswith("bank."):
        label = BANK_NAMES.get(row.step.removeprefix("bank."), "банковский шаг")
        if row.outcome != "ok":
            status = f" (HTTP {facts['httpStatus']})" if facts.get("httpStatus") else ""
            if row.outcome == "rejected":
                return f"Банк отклонил поручение на шаге «{label}». Проверьте реквизиты и остаток."
            return f"Не удалось завершить шаг «{label}»{status}. Обновите данные и повторите запрос."
        suffix = ""
        if facts.get("documentId"):
            suffix = f", документ {facts['documentId']}"
        if facts.get("resultCount") is not None:
            suffix = f", получено записей: {facts['resultCount']}"
        return f"Банк: {label}{suffix}."
    if row.step == "payment.decision":
        verb = "подтвердил" if facts["decision"] == "confirm" else "отменил"
        return f"Пользователь {verb} версию {facts['draftVersion']} на {facts['amount']} {facts['currency']}."
    if row.step == "payment.validation":
        return {
            "STALE_VERSION": f"Запрошена версия {facts['draftVersion']}, версия черновика {facts['currentVersion']}. Обновите диалог и проверьте текущий статус.",
            "INSUFFICIENT_FUNDS": "Проверка показала, что остатка недостаточно. Измените сумму или счёт.",
            "IDEMPOTENCY_CONFLICT": "Идентификатор уже связан с другим запросом. Проверьте исходное решение.",
        }.get(
            facts["code"],
            "Не удалось подтвердить исходные реквизиты. Подготовьте новый черновик.",
        )
    if row.step == "payment.search":
        return (
            f"Поиск исполненных платежей: период {facts.get('dateFrom') or 'без начала'} — "
            f"{facts.get('dateTo') or 'без конца'}, УНП {facts['recipientUnp']}, совпадений {facts['matches']}."
            + (
                " Попробуйте другой период или получателя."
                if facts["matches"] == 0
                else ""
            )
        )
    if row.step == "legal.retrieval":
        if row.outcome == "supported":
            period = _display_date(facts.get("applicableDate"))
            filing = _display_date(facts.get("filingDate"))
            payment = _display_date(facts.get("paymentDate"))
            if period and filing and payment:
                return (
                    f"Для отчётного периода по {period} сроки проверены по Налоговому "
                    f"кодексу и календарю рабочих дней. Подать декларацию нужно до {filing} "
                    f"включительно, уплатить налог — до {payment} включительно."
                )
            if period:
                return f"Ответ основан на нормах, действующих на {period}."
            return "Для ответа проверены официальные источники."
        reasons = {
            "corpus_unavailable": "Правовые источники временно недоступны.",
            "topic_outside": "Для этой темы или категории плательщика нет проверенных материалов.",
            "sources_incomplete": "Для заданного периода не удалось подтвердить сроки по источникам.",
            "calendar_incomplete": "Для переноса срока не хватает данных о рабочих днях.",
        }
        return reasons.get(
            str(facts.get("reason")), "Для ответа нужны дополнительные сведения."
        )
    if row.step != "response":
        return None
    if "balance" in facts and "remaining" in facts:
        expenses = ", ".join(str(item["amount"]) for item in facts.get("expenses", []))
        result = f"Остаток {facts['balance']} {facts['currency']}, расходы {expenses or 'не указаны'}, прогноз {facts['remaining']} до {facts['until']}."
        if isinstance(deficit := facts.get("firstDeficit"), dict):
            result += f" Первый дефицит {deficit['amount']} {facts['currency']} на {deficit['date']}."
        return result
    if row.outcome == "draft":
        return f"Подготовлена версия {facts['draftVersion']} на {facts['amount']} {facts['currency']}. Проверенный остаток {facts['availableBalance']}."
    if row.outcome == "search_result":
        return (
            "Выбрана операция: "
            + ", ".join(
                f"№ {item['documentId']} от {item['date']} на {item['amount']} {item['currency']}"
                for item in facts["items"]
            )
            + "."
        )
    if row.outcome == "clarification":
        labels = {
            "amount": "сумма",
            "recipient": "получатель",
            "payerAccount": "счёт",
            "period": "период",
            "purpose": "назначение",
            "documentId": "ID документа",
            "recipientAccount": "счёт получателя",
            "currency": "валюта",
            "intent": "действие",
            "until": "срок",
        }
        missing = ", ".join(labels.get(key, key) for key in facts.get("missing", []))
        if facts.get("reason") == "invalid_amount":
            return "Сумма должна быть положительной. Укажите исправленную сумму."
        if facts.get("reason") == "confirmation_context":
            return "Подтверждение не связано с показанной версией карточки. Используйте кнопку на актуальной карточке."
        return (
            f"Нужно уточнить: {missing}."
            if missing
            else "Для продолжения нужно уточнение."
        )
    if row.outcome == "error":
        return "Ответ завершился ошибкой. Повторите указанный в ответе шаг после устранения причины."
    return None


async def explain(
    session: AsyncSession,
    owner: int,
    trace_id: UUID,
    *,
    reply_trace: UUID | None = None,
    conversation: UUID | None = None,
) -> Message:
    query = select(TraceEvent).where(
        TraceEvent.trace_id == trace_id, TraceEvent.owner_id == owner
    )
    if conversation is not None:
        query = query.where(TraceEvent.conversation_id == conversation)
    rows = list(await session.scalars(query.order_by(TraceEvent.id)))
    if not rows:
        raise ApiError(404, "TRACE_NOT_FOUND", "Сохранённое объяснение недоступно.")
    steps = [description for row in rows if (description := _describe(row))]
    sources: list[str] = []
    assumptions: list[str] = []
    for row in rows:
        sources.extend(row.facts.get("sourceIds") or [])
        assumptions.extend(row.facts.get("assumptions") or [])
        assumptions.extend(row.facts.get("unknownExpenses") or [])
    legal: dict[str, JsonValue] = {}
    if any(row.step == "response" and row.outcome == "legal_answer" for row in rows):
        saved = await session.scalar(
            select(ConversationTurn.assistant_message).where(
                ConversationTurn.trace_id == trace_id,
                ConversationTurn.conversation_id == rows[0].conversation_id,
            )
        )
        if saved and saved.get("kind") == "legal_answer":
            citations = saved["data"].get("citations", [])
            legal = {
                "sourceIds": list(dict.fromkeys(sources)),
                "citations": citations,
            }
            sources = [
                " · ".join(filter(None, (citation["title"], citation["locator"])))
                for citation in citations
            ]
            if not steps:
                steps = [saved["text"]]
    return Message(
        messageId=uuid5(NAMESPACE_URL, f"bubi:explanation:{reply_trace or trace_id}"),
        traceId=reply_trace or trace_id,
        role="assistant",
        kind="explanation",
        text=" ".join(steps)
        if steps
        else "Для ответа банковские или правовые данные не использовались.",
        data={
            "steps": steps,
            "sources": list(dict.fromkeys(sources)),
            "assumptions": list(dict.fromkeys(assumptions)),
            "explainedTraceId": str(trace_id),
            **legal,
        },
    )


async def latest_explanation(
    session: AsyncSession,
    owner: int,
    conversation: UUID,
    trace: UUID,
) -> Message:
    previous = await session.scalar(
        select(TraceEvent.trace_id)
        .where(
            TraceEvent.conversation_id == conversation,
            TraceEvent.owner_id == owner,
            TraceEvent.trace_id != trace,
            (TraceEvent.step == "payment.decision")
            | (
                (TraceEvent.step == "response")
                & TraceEvent.outcome.in_(
                    [
                        "search_result",
                        "draft",
                        "forecast",
                        "error",
                        "clarification",
                        "legal_answer",
                    ]
                )
            ),
        )
        .order_by(TraceEvent.id.desc())
        .limit(1)
    )
    if previous:
        return await explain(
            session, owner, previous, reply_trace=trace, conversation=conversation
        )
    return Message(
        messageId=uuid5(NAMESPACE_URL, f"bubi:explanation:{trace}"),
        traceId=trace,
        role="assistant",
        kind="explanation",
        text="В диалоге пока нет ответа с сохранённым объяснением.",
        data={"steps": [], "sources": [], "assumptions": []},
    )
