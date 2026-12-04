import re
from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.bank_gateway import BankGateway
from app.chat_model import ChatModel
from app.conversation_schemas import Message
from app.forecast import forecast_from_inputs
from app.forecast_input import ForecastContext, merge_entry, now_minsk, parse_forecast
from app.legal_answers import (
    LegalQuery,
    _answer,
    answer_legal,
    is_legal_question,
    parse_legal,
    period_followup,
    without_period,
)
from app.legal_documents import asks_about_other_law, document_reply
from app.legal_ip import ip_legal_reply, tax_nonpayment_reply
from app.legal_tax import TaxContext, tax_guidance
from app.local_chat import LocalChat
from app.models import Conversation

_MIXED = re.compile(
    r"\b(?:хватит|хватает|достаточно\s+денег|остаток|дефицит|прогноз)\b"
)
_BARE_MIXED = re.compile(
    r"^когда\s+(?:платить|уплатить)\s+и\s+хватит\s+ли(?:\s+денег)?[?!.]?$"
)
_FINANCE_FOLLOWUP = re.compile(
    r"^(?:(?:с|со|на|до|по)\s+|сумма\b|налог\b|[+-]?\d|by\d{2})"
)


class LegalContext(BaseModel):
    query: LegalQuery
    mixed: bool = False
    waiting: bool = False
    user_until: date | None = None
    tax: TaxContext | None = None
    forecast: ForecastContext = Field(
        default_factory=lambda: ForecastContext(waiting=True, unresolved=["tax"])
    )


async def legal_reply(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    model: ChatModel | None,
    text: str,
    trace: UUID,
) -> Message | None:
    command = text.casefold().strip()
    today = now_minsk().date()
    context = (
        LegalContext.model_validate(conversation.legal_context)
        if conversation.legal_context
        else None
    )
    nonpayment = await tax_nonpayment_reply(
        session, conversation, command, trace, today
    )
    if nonpayment is not None:
        return nonpayment
    tax, updated = tax_guidance(command, context.tax if context else None, trace, today)
    if tax is not None:
        context = context or LegalContext(query=parse_legal(""))
        context.tax = updated
        conversation.legal_context = context.model_dump(mode="json")
        return tax
    document = await document_reply(session, model, command, trace, today)
    legal_reference = document or await ip_legal_reply(
        session, conversation, command, trace, today
    )
    if (
        context
        and context.tax
        and (legal_reference is None or not legal_reference.data.get("citations"))
    ):
        context.tax = None
        conversation.legal_context = context.model_dump(mode="json")
    if legal_reference is not None:
        return legal_reference
    bare_mixed = bool(_BARE_MIXED.fullmatch(command))
    requesting_legal = is_legal_question(command)
    period_update = period_followup(command)
    continuation = context is not None and (
        bare_mixed
        or (
            context.waiting
            and (
                period_update
                or (
                    context.mixed
                    and _FINANCE_FOLLOWUP.match(command)
                    and not requesting_legal
                )
            )
        )
    )
    if not continuation and not bare_mixed and not requesting_legal:
        if asks_about_other_law(command):
            return _answer(
                trace,
                "insufficient_sources",
                today,
                "В правовом корпусе нет проверенных источников по этому вопросу.",
            )
        return None
    if not continuation or context is None:
        context = LegalContext(
            query=parse_legal(command), mixed=bool(_MIXED.search(command))
        )
    elif period_update:
        context.query = parse_legal(command, context.query)
    if bare_mixed:
        context.mixed = True

    reply, due, fragments = await answer_legal(session, context.query, trace, today)
    if isinstance(model, LocalChat):
        query = context.query
        fiscal = f"{query.quarter or '?'} квартал {query.year or '?'}"
        regime = {
            "income_tax_ip": "подоходный налог",
            "other": "другой режим",
            None: "режим не указан",
        }[query.regime]
        payer = {"ip": "ИП", "other": "иной плательщик", None: "категория не указана"}[
            query.payer
        ]
        question = (
            f"Когда подать декларацию и уплатить налог ({payer}, {regime}, {fiscal})?"
            if query.topic == "deadline"
            else "Вопрос вне сроков декларации и уплаты."
        )
        extracted = await model.extract_legal(question, fragments)
        emit("legal.extract", "ok" if extracted == query else "fallback")

    context.waiting = reply.data["status"] == "needs_context"
    if context.mixed:
        await _attach_forecast(
            session, conversation, bank, command, trace, context, reply, due
        )
    retained = context if context.waiting else LegalContext(query=context.query)
    conversation.legal_context = retained.model_dump(mode="json")
    return reply


async def _attach_forecast(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    command: str,
    trace: UUID,
    context: LegalContext,
    reply: Message,
    due: date | None,
) -> None:
    request = parse_forecast(
        without_period(command), now_minsk().date(), context.forecast
    )
    forecast = context.forecast
    tax = request.entries.get("tax")
    if tax is not None and tax.amount is None and tax.due is None and not tax.settled:
        request.entries.pop("tax")
        tax = None
    remaining = forecast.entries.get("tax")
    if tax and remaining:
        tax = merge_entry(remaining, tax)
    tax = tax or remaining
    if request.until is not None:
        context.user_until = request.until
    request.until = due or context.user_until
    if tax and not tax.settled:
        tax.due = request.until
        request.entries["tax"] = tax
    if not request.until or tax is None or tax.amount is None or tax.amount <= 0:
        if request.account is not None:
            forecast.account = request.account
        if request.account_position is not None:
            forecast.account_position = request.account_position
        forecast.until = request.until
        forecast.entries.update(request.entries)
        context.waiting = True
        if tax is None or tax.amount is None or tax.amount <= 0:
            reply.text += " Для прогноза укажите положительную сумму налога в BYN."
        if request.until is None and reply.data["status"] != "needs_context":
            reply.text += " Для отдельного прогноза укажите дату."
        return
    if request.until < now_minsk().date():
        reply.text += " Этот срок уже прошёл. Для нового прогноза укажите будущую дату отдельным запросом."
        return
    projection = await forecast_from_inputs(
        session, conversation, forecast, request, bank, trace
    )
    reply.text += " " + projection.text
    if projection.kind == "forecast":
        reply.data["forecast"] = projection.data
    else:
        context.waiting = True
