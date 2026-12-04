import re
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import emit
from app.bank_gateway import BankGateway
from app.chat_model import ChatDecision, ChatModel, ChatRole
from app.chat_privacy import public_chat_text
from app.conversation_schemas import Message
from app.disbursements import disbursement_reply
from app.forecast import forecast_reply
from app.forecast_input import (
    ForecastContext,
    forecast_intent,
    now_minsk,
    parse_forecast,
)
from app.legal_workflow import legal_reply
from app.local_chat import LocalChat
from app.models import Conversation, ConversationTurn, PaymentDecision
from app.payment_input import (
    DIRECT_TRANSFER,
    PaymentContext,
    PaymentInput,
    is_payment_history_question,
    parse_payment,
)
from app.payment_workflow import active_draft, last_executed_payment, payment_reply

_FINANCIAL = re.compile(
    r"\b(?:плат[её]ж|оплат|перевод|деньг|денег|расход|аренд|сч[её]т|остат|баланс"
    r"|транзакц|перечисл|контрагент|получател|валют|документ|сумм|черновик|реквизит|рубл|финанс)\w*"
)
_PAYMENT_COMMAND = re.compile(
    r"\b(?:плат[её]ж|оплат|перевод|деньг|денег|транзакц|перечисл|получател|документ|сумм|черновик|реквизит)\w*"
)
_COMMAND_SIGNAL = re.compile(
    r"\b(?:подним|най|ищ|посмотр|покаж|отыщ|достан|собер|созд|сдела|сформ|оформ|подготов"
    r"|поправ|измени|поменя|исправ|перечисл|хочу|нужно|нужен|последн|спрогноз|прогноз|хватит)\w*"
)
_OUT_OF_SCOPE = (
    "Я помогаю с платежами, прогнозом остатка и вопросами о законодательстве для ИП."
)
_CERTIFICATE = re.compile(
    r"\bсправк\w*\b(?=[^.!?]*\b(?:получ\w*|официальн\w*|"
    r"об отсутствии|из налоговой|для предпринимател\w*)\b)"
    r"|\b(?:получ|закаж|заказ|выда|оформ|сформир|скача|запрос)\w*"
    r"[^.!?]{0,70}\bсправк\w*\b"
)
_OFF_TOPIC = re.compile(
    r"^(?:пожалуйста[,\s]*)?(?:(?:расскажи|напиши|придумай)\w*\s+(?:мне\s+)?"
    r"(?:анекдот|шутк|стих|сказк)\w*|(?:покажи|скажи|дай)\w*\s+(?:прогноз\s+)?погод\w*"
    r"|какая\s+(?:сегодня\s+|завтра\s+)?погод\w*)\b"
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


def _supplies_payment_field(
    context: PaymentContext, request: PaymentInput, text: str
) -> bool:
    missing = context.missing
    return request.intent is None and (
        ("amount" in missing and request.amount is not None)
        or ("documentId" in missing and request.document_id is not None)
        or (
            "recipient" in missing
            and (
                request.recipient_unp is not None
                or bool(re.match(r"^(?:для\s+)?(?:ооо|оао|зао|ип|уп|чуп)\s+\S", text))
            )
        )
        or ("recipientAccount" in missing and request.recipient_iban is not None)
        or (
            "payerAccount" in missing
            and (
                request.iban is not None
                or request.account_position is not None
                or request.same_account
            )
        )
        or (
            "purpose" in missing
            and request.purpose is not None
            and bool(
                re.match(
                    r"^(?:назначение\s*(?:[:=]|на\b)|(?:оплата|предоплата|доплата|аванс|за)\b)",
                    text,
                )
            )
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
    *,
    result: ChatDecision | None = None,
) -> Message:
    if model is not None:
        result = await model.reply(text, await _chat_history(session, conversation))
    if result is not None:
        if result.category == "out_of_scope":
            return _message(trace, "assistant_text", _OUT_OF_SCOPE)
        if result.category == "unsupported_operation":
            return _message(trace, "error", _UNAVAILABLE_OPERATION)
        if result.category == "clarification" and result.text:
            return _message(trace, "clarification", result.text)
        if result.category == "chat" and result.text and public_chat_text(text):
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
    if _CERTIFICATE.search(command):
        return _message(
            trace,
            "error",
            "Буби пока не выдаёт официальные справки. В разделе «Документы» доступны платёжные документы.",
        )
    legal = await legal_reply(session, conversation, bank, model, text, trace)
    if legal is not None:
        return legal
    if _OFF_TOPIC.match(command):
        return _message(trace, "assistant_text", _OUT_OF_SCOPE)
    explicit_forecast = not (
        _INFORMATION.match(command.strip('«"')) or _GENERAL_REQUEST.match(command)
    ) and forecast_intent(text) and (
        _FINANCIAL.search(command)
        or re.fullmatch(r"(?:сделай |посчитай )?(?:финансовый )?прогноз[.!?]?", command)
    )
    if not explicit_forecast and not _INFORMATION.match(command):
        disbursement = await disbursement_reply(
            session, conversation, bank, text, trace
        )
        if disbursement is not None:
            return disbursement

    unavailable = _unsupported(command)
    if unavailable and not explicit_forecast and not _INFORMATION.match(command.strip('«"')):
        return _message(
            trace, "error", f"Операция «{unavailable}» пока недоступна в Буби."
        )

    if is_payment_history_question(command):
        return await payment_reply(
            session, conversation, bank, text, trace, intent="search"
        )

    if re.fullmatch(r"(?:хочу\s+)?оплатить сч[её]т[.!]?", command):
        return await payment_reply(
            session,
            conversation,
            bank,
            text,
            trace,
            intent="draft",
            from_directory=True,
        )

    payment = (
        PaymentContext.model_validate(conversation.payment_context)
        if conversation.payment_context
        else None
    )
    parsed = parse_payment(
        text,
        missing=payment.missing if payment else None,
        from_directory=payment.from_directory if payment else False,
    )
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
    bank_request = bool(
        parsed.intent
        and (
            _PAYMENT_COMMAND.search(command) or parsed.currency or parsed.recipient_unp
        )
    )
    payment_followup = bool(payment and _payment_followup(payment, parsed, command))
    supplies_payment_field = bool(
        payment and _supplies_payment_field(payment, parsed, command)
    )
    pending_payer = (
        payment if payment and payment.intent == "draft" and payment.amount is not None
        and "payerAccount" in payment.missing else None
    )
    if explicit_forecast:
        reply = await forecast_reply(
            session, conversation, bank, text, trace, pending_payment=pending_payer
        )
        if reply is not None:
            return reply
    if forecast and forecast.waiting and not general and parsed.intent is None:
        followup = parse_forecast(text, now_minsk().date(), forecast)
        if (
            forecast.payer_preview or not supplies_payment_field
        ) and (
            followup.until or followup.account or followup.account_position is not None
            or followup.entries or followup.invalid_date or command == "повтори запрос"
        ):
            reply = await forecast_reply(
                session, conversation, bank, text, trace,
                pending_payment=pending_payer if forecast.payer_preview else None,
            )
            if reply is not None:
                return reply
    if (
        payment
        and payment.from_directory
        and parsed.intent is None
        and not _INFORMATION.match(command.strip('«"'))
        and (
            supplies_payment_field
            or payment_followup
            or "recipient" in payment.missing
            and re.fullmatch(r'[а-яёa-z«"][а-яёa-z«»"\s-]{0,80}', command)
        )
    ):
        return await payment_reply(session, conversation, bank, text, trace)

    repeat_request = bool(
        re.match(
            r"^(?:пожалуйста[,\s]+)?(?:повтори(?:те)?|повторно\s+(?:подготов\w*|созда\w*))\b",
            command,
        )
        and re.search(r"\b(?:плат[её]ж|оплат)\w*", command)
    )
    executed: PaymentDecision | None = None
    decision = None
    if isinstance(model, LocalChat) or repeat_request:
        executed = await last_executed_payment(session, conversation)
    if isinstance(model, LocalChat):
        draft = await active_draft(session, conversation)
        state = (
            f"Активный черновик: {'есть' if draft else 'нет'}. "
            f"Исполненный платёж в этом диалоге: {'есть' if executed else 'нет'}. "
            f"Исходный платёж найден ранее: {'да' if payment and payment.source_document_id else 'нет'}. "
            f"Ожидающая операция: {payment.intent if payment and payment.missing else 'нет'}. "
            f"Недостающие поля: {', '.join(payment.missing) if payment else ''}. "
            f"В реплике указана сумма: {'да' if parsed.amount is not None else 'нет'}. "
            f"В реплике выбран счёт: {'да' if parsed.iban or parsed.account_position is not None else 'нет'}. "
            f"Ожидается уточнение для прогноза: {'да' if forecast and forecast.waiting else 'нет'}."
        )
        decision = await model.route(
            text,
            await _chat_history(session, conversation),
            state,
            supplies_payment_field=supplies_payment_field,
        )
        emit(
            "chat.route",
            "model" if decision else "fallback",
            category=decision.category if decision else None,
        )
        model = None

    if _INFORMATION.match(command.strip('«"')) or _GENERAL_REQUEST.match(command):
        return await _free_chat(
            session, conversation, model, text, trace, result=decision
        )
    transfer_request = parsed.intent == "draft" and bool(
        DIRECT_TRANSFER.match(command) and (bank_request or parsed.amount is not None)
    )
    prepare_request = (
        parsed.intent == "draft"
        and parsed.amount is not None
        and re.match(r"^(?:пожалуйста[,\s]+)?подготовь(?:те)?\s+", command)
        and not (payment and payment.source_document_id is not None)
    )
    direct_payment = transfer_request or prepare_request
    new_payment = direct_payment or parsed.intent == "search_then_draft"
    if new_payment or supplies_payment_field:
        if forecast and forecast.waiting and new_payment:
            forecast.waiting = False
            conversation.forecast_context = forecast.model_dump(mode="json")
        return await payment_reply(
            session,
            conversation,
            bank,
            text,
            trace,
            from_directory=direct_payment and not (
                parsed.document_id is not None
                or parsed.latest
                or parsed.same_contract
                or parsed.same_account
                or parsed.date_from is not None
                or parsed.invalid_period
            ),
        )
    if (
        repeat_request
        and executed is not None
        and (decision is None or decision.category in {"draft", "clarification"})
    ):
        return await payment_reply(
            session,
            conversation,
            bank,
            text,
            trace,
            intent="repeat",
            executed=executed,
        )
    if decision is not None:
        if decision.category == "repeat" and executed is None:
            return _message(trace, "clarification", "Какой платёж вы хотите повторить?")
        if decision.category == "forecast" and (finance or forecast is not None):
            reply = await forecast_reply(
                session,
                conversation,
                bank,
                text,
                trace,
                explicit_intent=True,
                pending_payment=pending_payer,
            )
            if reply is not None:
                return reply
        if decision.category in {
            "chat",
            "clarification",
            "out_of_scope",
            "unsupported_operation",
        } and not (
            decision.category in {"clarification", "out_of_scope"}
            and (bank_request or payment_followup)
            and not command.startswith("не ")
        ):
            return await _free_chat(
                session, conversation, None, text, trace, result=decision
            )
        if decision.category in {
            "search",
            "draft",
            "search_then_draft",
            "edit",
            "repeat",
        } and (
            finance or payment_followup or (decision.category == "repeat" and executed)
        ):
            # Follow-ups supply data for the pending operation instead of starting it over.
            keep_context = (
                payment is not None
                and decision.category == payment.intent
                and parsed.intent is None
                and payment_followup
            )
            if forecast and forecast.waiting and not keep_context:
                forecast.waiting = False
                conversation.forecast_context = forecast.model_dump(mode="json")
            return await payment_reply(
                session,
                conversation,
                bank,
                text,
                trace,
                intent=None if keep_context else decision.category,
                executed=executed,
            )
    if not general and (bank_request or payment_followup):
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
                    pending_payment=pending_payer,
                )
                if reply is not None:
                    return reply
            if decision.category in {"search", "draft", "search_then_draft", "edit"}:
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
