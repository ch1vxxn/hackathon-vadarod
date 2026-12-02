import re
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank_gateway import BankGateway, BankReadError
from app.conversation_schemas import DraftDetails, Message
from app.models import Client, Conversation, Document, PaymentDraft
from app.payment_input import IBAN, parse_payment
from app.payment_workflow import CENT, PENDING, active_draft, draft_view
from app.schemas import DemoDisbursements, DemoSalary, FixtureClient

Operation = Literal["payroll", "personal", "tax"]
REGISTER_ATTRIBUTE = "BUBI_PAYROLL_REGISTER"
_PAYROLL = re.compile(
    r"\b(?:выплат|перевед|начисл|оплат|подготов)\w*[^.!?]*\bзарплат\w*"
)
_PERSONAL = re.compile(
    r"\b(?:перевес|перевед|перечисл|перевод|вывест|вывод|вывед)\w*[^.!?]*"
    r"\b(?:себе|на\s+(?:(?:свой|свою|мой|мою)\s+)?(?:личн\w*\s+(?:сч[её]т|карт\w*)|(?:свой|свою|мой|мою)\s+(?:сч[её]т|карт\w*)))\b"
)

_TAX = re.compile(
    r"\b(?:уплат|заплат|оплат|перевед|перечисл|подготов)\w*[^.!?]*"
    r"\b(?:налог\w*|подоходн\w*|ндс|нпд|усн|фсзн)\b"
)
_OTHER_TAX = re.compile(
    r"\b(?:ндс|нпд|усн|фсзн|един\w+\s+налог\w*|профессиональн\w+\s+доход\w*)\b"
)
_TAX_PERIOD = re.compile(
    r"\bза\s+(?:(?P<quarter>[1-4])(?:-й)?\s+квартал\w*(?:\s+(?P<year>20\d{2}))?)\b"
)


def demo_configuration(client: Client | None) -> DemoDisbursements | None:
    return (
        FixtureClient.model_validate(client.profile).demo_disbursements
        if client
        else None
    )


def payroll_recipients(config: DemoDisbursements, register: str) -> list[DemoSalary]:
    if register == config.payroll_period:
        return config.payroll
    return [
        employee
        for employee in config.payroll
        if register == f"{config.payroll_period}:{employee.iban}"
    ]


async def payroll_paid(
    session: AsyncSession, owner: int, register: str, accounts: list[str] | None = None
) -> bool:
    period, _, employee = register.partition(":")
    registers = (
        [period, register]
        if employee
        else [period, *(f"{period}:{iban}" for iban in accounts or [])]
    )
    match = or_(
        *(
            Document.payload["attributes"].contains(
                [{"enumName": REGISTER_ATTRIBUTE, "value": key}]
            )
            for key in dict.fromkeys(registers)
        )
    )
    return (
        await session.scalar(
            select(Document.id)
            .where(
                Document.client_id == owner,
                Document.status_id == 17041,
                match,
            )
            .limit(1)
        )
        is not None
    )


def payroll_purpose(config: DemoDisbursements, employees: list[DemoSalary]) -> str:
    lines = [f"Зарплата за {config.payroll_period} (тестовая ведомость)."]
    lines.extend(f"{row.name}: {row.amount:.2f} BYN, {row.iban}." for row in employees)
    return " ".join(lines)


async def disbursement_reply(
    session: AsyncSession,
    conversation: Conversation,
    bank: BankGateway,
    text: str,
    trace: UUID,
) -> Message | None:
    command = text.casefold().strip()
    if re.match(r"^(?:не\b|как\b|почему\b)", command):
        return None
    explicit: Operation | None = None
    if _PAYROLL.search(command):
        explicit = "payroll"
    elif _PERSONAL.search(command):
        explicit = "personal"
    elif _TAX.search(command):
        explicit = "tax"

    previous = conversation.payment_context or {}
    pending = previous.get("disbursement")
    choosing = pending == "payroll" and previous.get("register") is None
    choice = re.fullmatch(r"(?:сотрудник\s+)?([1-9]\d*)|всем(?: сотрудникам)?", command)
    request = parse_payment(
        text if not (choosing and choice) else "",
        missing=["payerAccount"] if pending in {"payroll", "personal"} else None,
    )
    selected = request.account_position is not None
    if (
        explicit is None
        and pending not in {"payroll", "personal", "tax"}
        and request.intent != "edit"
    ):
        return None
    active = await active_draft(session, conversation)
    card = draft_view(active) if active else None
    edit = bool(
        card
        and card.operation != "supplier"
        and request.intent == "edit"
        and not explicit
    )
    operation = explicit or (card.operation if card and edit else pending)
    if operation not in {"payroll", "personal", "tax"}:
        return None
    if not (
        explicit
        or edit
        or (
            pending
            and not request.intent
            and (
                request.amount is not None
                or selected
                or request.iban
                or (choosing and choice)
            )
        )
    ):
        if request.intent in {"draft", "search", "search_then_draft"}:
            conversation.payment_context = None
        return None

    def reply(
        message: str, *, missing: list[str] | None = None, code: str | None = None
    ) -> Message:
        return Message(
            messageId=uuid4(),
            traceId=trace,
            role="assistant",
            kind="error" if code else "clarification",
            text=message,
            data={"code": code} if code else {"missing": missing or []},
        )

    client = await session.get(Client, conversation.owner_id)
    config = demo_configuration(client)
    if client is None or config is None:
        return reply(
            "Для этого клиента демосценарий пока недоступен.",
            code="UNSUPPORTED_OPERATION",
        )
    tax = config.tax if operation == "tax" else None
    if operation == "tax":
        if tax is None:
            return reply(
                "Для клиента нет тестовых бюджетных реквизитов.",
                code="UNSUPPORTED_OPERATION",
            )
        if _OTHER_TAX.search(command):
            return reply(
                "В демо доступен подоходный налог ИП.", code="UNSUPPORTED_OPERATION"
            )
        period = _TAX_PERIOD.search(command)
        if re.search(r"\bза\s", command) and (
            period is None
            or int(period["quarter"]) != tax.quarter
            or (period["year"] and int(period["year"]) != tax.year)
        ):
            return reply(
                f"В демо доступна уплата за {tax.quarter} квартал {tax.year} года.",
                code="TAX_PERIOD_UNAVAILABLE",
            )
    if request.currency not in {None, "BYN"}:
        return reply("Для этой операции укажите сумму в BYN.", missing=["amount"])
    retained = previous if pending == operation and not edit else {}
    saved_amount = retained.get("amount")
    amount = request.amount
    if amount is None and isinstance(saved_amount, str):
        amount = Decimal(saved_amount)
    payer = retained.get("payer")
    if edit and card:
        payer = card.payerAccount
        if request.amount_delta is not None:
            amount = card.amount + request.amount_delta
        elif amount is None:
            amount = card.amount

    # IBANs from the message only select a business account or verify the
    # configured personal account. They never define a new beneficiary.
    supplied = set(re.findall(rf"\b{IBAN}\b", text.upper()))
    if operation == "personal":
        supplied.discard(config.personal.iban)
    if tax:
        # A destination supplied in the request must match the budget fixture.
        for iban in re.findall(
            rf"\bна\s+(?:сч[её]т\s+)?({IBAN})\b", text, re.IGNORECASE
        ):
            if iban.upper() != tax.iban:
                return reply(
                    "Указанный IBAN не совпадает с тестовым бюджетным счётом.",
                    code="INVALID_RECIPIENT",
                )
        supplied.discard(tax.iban)
    if len(supplied) > 1:
        return reply("Укажите один расчётный счёт списания.", missing=["payerAccount"])
    register = retained.get("register")
    employees: list[DemoSalary] = []
    try:
        accounts = (await bank.profile()).accounts
        if supplied:
            payer = next(iter(supplied))
        if selected:
            position = request.account_position
            assert position is not None
            payer = accounts[position] if position < len(accounts) else None
        elif not supplied and payer is None and len(accounts) == 1:
            payer = accounts[0]
        if supplied and not supplied.issubset(accounts):
            return reply(
                "Укажите свой расчётный счёт. Получатель берётся из настроек демо-клиента.",
                missing=["payerAccount"],
            )
        if (
            operation == "personal"
            and re.search(r"\bна\s+BY[0-9]{2}", text, re.IGNORECASE)
            and config.personal.iban not in text.upper()
        ):
            return reply(
                "Этот IBAN не совпадает с личным счётом ИП.", code="INVALID_RECIPIENT"
            )

        if operation == "payroll":
            if request.invalid_period or (
                request.date_from
                and request.date_from.strftime("%Y-%m") != config.payroll_period
            ):
                return reply(
                    f"В демо доступна ведомость только за {config.payroll_period}.",
                    code="PAYROLL_PERIOD_UNAVAILABLE",
                )
            if await payroll_paid(
                session, conversation.owner_id, config.payroll_period
            ):
                return reply(
                    "Эта зарплатная ведомость уже выплачена.",
                    code="PAYROLL_ALREADY_PAID",
                )
            if edit and card:
                register = card.payrollRegisterId
            if register is None and choosing and choice:
                if choice[1] is None:
                    register = config.payroll_period
                elif len(choice[1]) <= 3 and 1 <= int(choice[1]) <= len(config.payroll):
                    employee = config.payroll[int(choice[1]) - 1]
                    register = f"{config.payroll_period}:{employee.iban}"
            if not isinstance(register, str):
                conversation.payment_context = {
                    "disbursement": operation,
                    "intent": "draft",
                    "payer": payer,
                    "amount": str(amount) if amount is not None else None,
                }
                options = [
                    {
                        "label": f"{row.name} · {row.amount:.2f} BYN",
                        "value": f"Сотрудник {i}",
                    }
                    for i, row in enumerate(config.payroll, 1)
                ]
                options.append(
                    {"label": "Всем сотрудникам", "value": "Всем сотрудникам"}
                )
                names = "\n".join(
                    f"{i}. {item['label']}" for i, item in enumerate(options[:-1], 1)
                )
                message = reply(
                    f"Кому выплатить зарплату?\n{names}\nВведите номер сотрудника или «Всем сотрудникам».",
                    missing=["employee"],
                )
                message.data["payrollOptions"] = options
                return message
            employees = payroll_recipients(config, register)
            if not employees:
                return reply(
                    "Сотрудник недоступен. Начните новый запрос на выплату.",
                    code="PAYROLL_CHANGED",
                )
            expected = sum((row.amount for row in employees), Decimal(0))
            if amount is not None and amount != expected:
                return reply(
                    f"В тестовой ведомости за {config.payroll_period} сумма {expected:.2f} BYN. Изменение ведомости в чате недоступно.",
                    code="PAYROLL_AMOUNT_MISMATCH",
                )
            if await payroll_paid(
                session,
                conversation.owner_id,
                register,
                [row.iban for row in employees],
            ):
                return reply(
                    "За этот период уже есть выплата по выбранной ведомости. Выберите сотрудника, которому ещё не выплачивали.",
                    code="PAYROLL_ALREADY_PAID",
                )
            amount = expected

        conversation.payment_context = {
            "disbursement": operation,
            "intent": "draft",
            "payer": payer,
            "register": register,
            "amount": str(amount) if amount is not None else None,
        }
        if amount is None or not CENT <= amount < Decimal(10**13):
            return reply(
                f"Укажите сумму подоходного налога за {tax.quarter} квартал {tax.year} года в BYN."
                if tax
                else "Укажите положительную сумму перевода в BYN.",
                missing=["amount"],
            )
        if not isinstance(payer, str) or payer not in accounts:
            message = reply(
                "С какого расчётного счёта списать деньги? Например, «с первого счёта».",
                missing=["payerAccount"],
            )
            message.data["accounts"] = list(accounts)
            return message
        balance = await bank.balance(payer)
    except BankReadError:
        return reply(
            "Не удалось получить счёт или остаток. Повторите запрос.",
            code="BANK_READ_FAILED",
        )

    if balance.currency.alphaCode != "BYN" or amount > balance.balance:
        return reply(
            "Выберите счёт в BYN с достаточным остатком.", missing=["payerAccount"]
        )

    payroll = operation == "payroll"
    recipient = tax or config.personal
    if tax:
        purpose = tax.purpose
        title = (
            f"Подготовил уплату подоходного налога на {amount:.2f} BYN в симуляторе."
        )
    elif payroll:
        purpose = payroll_purpose(config, employees)
        title = f"Ведомость за {config.payroll_period}, сотрудников: {len(employees)}. К выплате {amount:.2f} BYN."
    else:
        purpose = "Перевод ИП на подтверждённый личный счёт"
        title = f"Подготовил перевод {amount:.2f} BYN на личный счёт ИП."
    details = DraftDetails(
        amount=amount.quantize(CENT),
        currency="BYN",
        payerAccount=payer,
        recipientName=(
            employees[0].name if len(employees) == 1 else "Зарплатная ведомость"
        )
        if payroll
        else recipient.name,
        recipientAccount=config.payroll_iban if payroll else recipient.iban,
        recipientUnp=tax.unp if tax else str(client.profile["unp"]),
        recipientBic=tax.bic if tax else str(client.profile["branch"]["bic"]),
        purpose=purpose,
        availableBalance=balance.balance,
        operation=operation,
        payrollRegisterId=register if payroll else None,
    )
    payload = details.model_dump(mode="json")
    if edit and active is not None:
        draft = active
        if any(
            draft.details.get(key) != value
            for key, value in payload.items()
            if key != "availableBalance"
        ):
            draft.version += 1
        draft.details = payload
    else:
        if active is not None:
            active.status = "superseded"
        draft = PaymentDraft(
            id=uuid4(),
            conversation_id=conversation.id,
            owner_id=conversation.owner_id,
            version=1,
            status=PENDING,
            details=payload,
        )
        session.add(draft)
    conversation.payment_context = None
    return Message(
        messageId=uuid4(),
        traceId=trace,
        role="assistant",
        kind="draft",
        text=title,
        data=draft_view(draft).model_dump(mode="json"),
        actions=["confirm", "cancel"],
    )
