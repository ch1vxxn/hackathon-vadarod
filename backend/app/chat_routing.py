import re
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank_gateway import BankGateway
from app.chat_model import ChatModel, ChatRole
from app.chat_privacy import public_chat_text
from app.conversation_schemas import Message
from app.forecast import forecast_reply
from app.forecast_input import (
    ForecastContext,
    forecast_intent,
    now_minsk,
    parse_forecast,
)
from app.legal_workflow import legal_reply
from app.models import Conversation, ConversationTurn
from app.payment_input import PaymentContext, PaymentInput, parse_payment
from app.payment_workflow import payment_reply

_FINANCIAL = re.compile(
    r"\b(?:плат[её]ж|оплат|перевод|деньг|расход|аренд|сч[её]т|остат|баланс"
    r"|транзакц|перечисл|контрагент|получател|валют|документ|сумм|черновик|реквизит|рубл|финанс)\w*"
)
_PAYMENT_COMMAND = re.compile(
    r"\b(?:плат[её]ж|оплат|перевод|деньг|транзакц|перечисл|получател|документ|сумм|черновик|реквизит)\w*"
)
_COMMAND_SIGNAL = re.compile(
    r"\b(?:подним|най|ищ|посмотр|покаж|отыщ|достан|собер|созд|сдела|сформ|оформ|подготов"
    r"|поправ|измени|поменя|исправ|перечисл|хочу|нужно|нужен|последн|спрогноз|прогноз|хватит)\w*"
)
_UNAVAILABLE_OPERATION = "Эта операция пока недоступна в Буби. Можно найти платёж, подготовить черновик или рассчитать прогноз."
_INFORMATION = re.compile(
    r"^(?:а\s+)?(?:что такое|что значит|что умеешь|что ты умеешь|как работает|как пользоваться"
    r"|расскажи|объясни|почему|как (?:мне\s+)?(?:оплатить|подготовить|найти|посчитать))\b"
)
_NON_BANK = re.compile(
    r"\b(?:погод|температур|снег|времени|памяти|текст|стих|письм|шутк|анекдот|картинк|книг)\w*"
)
_GENERAL_REQUEST = re.compile(
    r"^(?:пожалуйста,\s*)?(?:напиш|сдела|состав|перевед|покаж|придума)\w*\s+"
    r"(?:мне\s+)?(?:пример\s+)?(?:текст|стих|письм|шутк|анекдот|картинк|прогноз погод)\w*"
)
_UNSUPPORTED = (
    ("Оплата налогов", r"\b(?:уплат|оплат|заплат|перевед)\w*[^.!?]*\bналог\w*"),
    ("Выплата зарплаты", r"\b(?:выплат|оплат|перевед|начисл)\w*[^.!?]*\bзарплат\w*"),
    ("Управление картой", r"\b(?:заблок|разблок|выпуст|перевыпуст)\w*[^.!?]*\bкарт\w*"),
    ("Перевод себе", r"\bперевед\w*[^.!?]*\b(?:себе|на свою карту)\b"),
    (
        "Обмен валют",
        r"\b(?:обменя|сконвертир|купи|продай)\w*[^.!?]*\b(?:валют|доллар|евро|рубл)\w*",
    ),
    (
        "Загрузка выписки",
        r"\b(?:скачай|выгрузи|сформируй|покажи|пришли|сделай)\w*[^.!?]*\bвыписк\w*",
    ),
    ("Оформление кредита", r"\b(?:оформ|откро|возьми|выдай)\w*[^.!?]*\bкредит\w*"),
    (
        "Отправка платежа",
        r"\b(?:подтверд|отправ|провед|выполн|отмени)\w*[^.!?]*\b(?:плат[её]ж|черновик)\w*",
    ),
)


def _message(
    trace: UUID,
    kind: Literal["assistant_text", "error", "clarification"],
    text: str,
) -> Message:
    return Message(
        messageId=uuid4(),
        traceId=trace,
        role="assistant",
        kind=kind,
        text=text,
        data=(
            {"code": "UNSUPPORTED_OPERATION"}
            if kind == "error"
            else {"missing": ["intent"]}
            if kind == "clarification"
            else {}
        ),
    )


def _social(text: str) -> str | None:
    message = text.strip(" ,.?!")
    if re.fullmatch(
        r"(?:привет\w*|здравствуй\w*|доброе утро|добрый (?:день|вечер)|hello|hi)(?:[,! ]+(?:буби|как дела)[!?]*)?",
        message,
    ):
        return "Привет! Я Буби. Чем могу помочь?"
    if re.fullmatch(
        r"(?:большое )?спасибо(?: большое| буби)?|благодарю(?: вас| тебя)?", message
    ):
        return "Пожалуйста! Если понадобится помощь, обращайтесь."
    if re.fullmatch(r"пока|до свидания|до встречи", message):
        return "До встречи!"
    if re.fullmatch(r"как (?:у тебя )?дела", message):
        return "Всё хорошо, спасибо! Как у вас дела?"
    if re.fullmatch(r"(?:что ты умеешь|что умеешь|чем (?:ты )?можешь помочь)", message):
        return "Я могу найти прошлый платёж, подготовить или изменить черновик и посчитать прогноз остатка по счёту."
    return None


def _unsupported(text: str) -> str | None:
    if text.startswith(("не ", "как ", "как мне ", "советуй ")):
        return None
    return next(
        (label for label, pattern in _UNSUPPORTED if re.search(pattern, text)), None
    )


def _payment_followup(
    context: PaymentContext,
    request: PaymentInput,
    text: str,
) -> bool:
    missing = set(context.missing)
    if not missing:
        return False
    if text == "повтори запрос":
        return "retry" in missing
    if (
        request.amount is not None
        or request.amount_delta is not None
        or request.currency
        or request.iban
        or request.recipient_iban
        or request.account_position is not None
        or request.same_account
        or request.same_contract
        or request.document_id
        or request.recipient_unp
        or request.latest
        or request.date_from
        or request.invalid_period
    ):
        return True
    if "purpose" in missing and re.match(
        r"^(?:назначение|оплат|предоплат|доплат|аванс|за\b)", text
    ):
        return True
    return "recipient" in missing and bool(
        re.fullmatch(
            r"(?:ооо|оао|зао|ип|уп)\s+.+|[«\"][^»\"]+[»\"]|[а-яёa-z][\w-]{1,35}", text
        )
    )


async def _chat_history(
    session: AsyncSession, conversation: Conversation
) -> list[tuple[ChatRole, str]]:
    rows = list(
        await session.scalars(
            select(ConversationTurn)
            .where(
                ConversationTurn.conversation_id == conversation.id,
                ConversationTurn.assistant_message["kind"].as_string()
                == "assistant_text",
            )
            .order_by(ConversationTurn.id.desc())
            .limit(3)
        )
    )
    history: list[tuple[ChatRole, str]] = []
    for row in reversed(rows):
        user, assistant = row.user_message["text"], row.assistant_message["text"]
        if (
            isinstance(user, str)
            and isinstance(assistant, str)
            and public_chat_text(user)
            and public_chat_text(assistant)
        ):
            history.extend((("user", user[:900]), ("assistant", assistant[:900])))
    return history


async def _free_chat(
    session: AsyncSession,
    conversation: Conversation,
    model: ChatModel | None,
    text: str,
    trace: UUID,
) -> Message:
    if model is not None:
        result = await model.reply(text, await _chat_history(session, conversation))
        if result is not None:
            if result.category == "unsupported_operation":
                return _message(trace, "error", _UNAVAILABLE_OPERATION)
            if result.category == "clarification" and result.text:
                return _message(trace, "clarification", result.text)
            if result.text:
                return _message(trace, "assistant_text", result.text)
    if not public_chat_text(text):
        return _message(
            trace,
            "assistant_text",
            "Сформулируйте вопрос без реквизитов или персональных данных, и я смогу ответить.",
        )
    return _message(
        trace,
        "assistant_text",
        "Свободный диалог сейчас недоступен. Могу найти прошлый платёж, подготовить черновик или рассчитать прогноз остатка.",
    )


async def route_chat(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    model: ChatModel | None,
    text: str,
    trace: UUID,
) -> Message:
    command = text.casefold().strip()
    social = _social(command)
    if social:
        return _message(trace, "assistant_text", social)
    legal = await legal_reply(session, conversation, bank, model, text, trace)
    if legal is not None:
        return legal
    if _INFORMATION.match(command.strip('«"')) or _GENERAL_REQUEST.match(command):
        return await _free_chat(session, conversation, model, text, trace)
    unavailable = _unsupported(command)
    if unavailable:
        return _message(
            trace, "error", f"Операция «{unavailable}» пока недоступна в Буби."
        )

    payment = (
        PaymentContext.model_validate(conversation.payment_context)
        if conversation.payment_context
        else None
    )
    parsed = parse_payment(text, missing=payment.missing if payment else None)
    finance = bool(
        _FINANCIAL.search(command)
        or parsed.currency
        or parsed.iban
        or parsed.recipient_unp
    )
    general = bool(_NON_BANK.search(command)) and not finance
    forecast = (
        ForecastContext.model_validate(conversation.forecast_context)
        if conversation.forecast_context
        else None
    )
    forecast_request = forecast_intent(text) and (
        finance
        or bool(
            re.fullmatch(
                r"(?:сделай |посчитай )?(?:финансовый )?прогноз[.!?]?", command
            )
        )
    )
    if forecast and forecast.waiting and not general and parsed.intent is None:
        followup = parse_forecast(text, now_minsk().date(), forecast)
        forecast_request = forecast_request or bool(
            followup.until
            or followup.account
            or followup.account_position is not None
            or followup.entries
            or followup.invalid_date
            or command == "повтори запрос"
        )
    if forecast_request:
        reply = await forecast_reply(session, conversation, bank, text, trace)
        if reply is not None:
            return reply

    bank_request = bool(
        parsed.intent
        and (
            _PAYMENT_COMMAND.search(command) or parsed.currency or parsed.recipient_unp
        )
    )
    if not general and (
        bank_request or (payment and _payment_followup(payment, parsed, command))
    ):
        if forecast and forecast.waiting and bank_request:
            forecast.waiting = False
            conversation.forecast_context = forecast.model_dump(mode="json")
        return await payment_reply(session, conversation, bank, text, trace)

    if finance and not general and _COMMAND_SIGNAL.search(command):
        decision = (
            await model.reply(text, [], intent_only=True) if model is not None else None
        )
        if decision is not None:
            if decision.category == "unsupported_operation":
                return _message(trace, "error", _UNAVAILABLE_OPERATION)
            if decision.category == "forecast":
                reply = await forecast_reply(
                    session,
                    conversation,
                    bank,
                    text,
                    trace,
                    explicit_intent=True,
                )
                if reply is not None:
                    return reply
            if (
                decision.category == "search"
                or decision.category == "draft"
                or decision.category == "edit"
            ):
                if forecast and forecast.waiting:
                    forecast.waiting = False
                    conversation.forecast_context = forecast.model_dump(mode="json")
                return await payment_reply(
                    session,
                    conversation,
                    bank,
                    text,
                    trace,
                    intent=decision.category,
                )
        return _message(
            trace,
            "clarification",
            "Какую операцию нужно выполнить: найти прошлый платёж, подготовить черновик или рассчитать прогноз?",
        )
    return await _free_chat(session, conversation, model, text, trace)
