import asyncio
from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from test_payment_decisions import decision_url, sms_proof
from test_payment_drafts import FIRST_ACCOUNT, open_chat, send

from app.disbursements import demo_configuration
from app.main import app
from app.models import Account, Client


@pytest.mark.parametrize(
    ("command", "amount", "operation"),
    [
        ("Хочу перевести себе деньги", "500.00", "personal"),
        ("Хочу выплатить зарплату", "2750.00", "payroll"),
    ],
)
async def test_disbursement_requires_sms_and_credits_exact_amounts(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    command: str,
    amount: str,
    operation: str,
) -> None:
    auth = headers()
    owner = 2000000020
    chat = await open_chat(client, auth)
    started = (await send(client, chat, auth, command)).json()
    assert started["kind"] == "clarification"
    if operation == "personal":
        assert started["data"]["missing"] == ["amount"]
        await send(client, chat, auth, "500 BYN")
    else:
        assert started["data"]["missing"] == ["employee"]
        assert len(started["data"]["payrollOptions"]) == 4
        await send(client, chat, auth, "Всем сотрудникам")
    result = (await send(client, chat, auth, "С первого счёта")).json()
    assert result["kind"] == "draft", result
    assert result["data"]["amount"] == amount
    assert result["data"]["operation"] == operation
    if operation == "personal":
        async with app.state.sessions() as session:
            config = demo_configuration(await session.get(Client, owner))
        assert config is not None
        assert result["data"]["payerAccount"] == FIRST_ACCOUNT
        assert result["data"]["recipientAccount"] == config.personal.iban
        assert result["data"]["recipientAccount"] != FIRST_ACCOUNT
        explicit_chat = await open_chat(client, auth)
        explicit = (
            await send(
                client,
                explicit_chat,
                auth,
                "Переведи 500 BYN на личный счёт с первого счёта",
            )
        ).json()
        assert explicit["kind"] == "draft"
        assert explicit["data"]["recipientAccount"] == config.personal.iban

    draft_id = result["data"]["draftId"]
    decision = {
        "actionId": str(uuid4()),
        "decision": "confirm",
        "version": result["data"]["version"],
        "channel": "WEB",
    }

    async def verify_balances(*, paid: bool) -> None:
        async with app.state.sessions() as session:
            config = demo_configuration(await session.get(Client, owner))
            assert config is not None
            expected_credits = (
                {row.iban: row.amount for row in config.payroll}
                if operation == "payroll"
                else {config.personal.iban: Decimal(amount)}
            )
            for iban in config.accounts:
                destination = await session.get(Account, (owner, iban))
                assert destination is not None
                assert destination.balance == (
                    expected_credits.get(iban, 0) if paid else 0
                )
            payer = await session.get(Account, (owner, FIRST_ACCOUNT))
            assert payer is not None
            assert payer.balance == Decimal(24950) - (Decimal(amount) if paid else 0)

    denied = await client.post(decision_url(draft_id), headers=auth, json=decision)
    assert denied.json()["data"]["code"] == "SMS_REQUIRED"
    await verify_balances(paid=False)

    if operation == "payroll":
        second_chat = await open_chat(client, auth)
        await send(client, second_chat, auth, command + " с первого счёта")
        second = (await send(client, second_chat, auth, "Всем сотрудникам")).json()
        assert second["kind"] == "draft"
        second_id = second["data"]["draftId"]
        second_body = {
            **decision,
            "actionId": str(uuid4()),
            **await sms_proof(client, auth, second_id),
        }
    decision.update(await sms_proof(client, auth, draft_id))
    if operation == "payroll":
        pair = await asyncio.gather(
            client.post(decision_url(draft_id), headers=auth, json=decision),
            client.post(decision_url(second_id), headers=auth, json=second_body),
        )
        assert sum(p.json()["data"].get("status") == "executed" for p in pair) == 1
        if pair[1].json()["data"].get("status") == "executed":
            draft_id, decision = second_id, second_body
        result = next(
            p.json() for p in pair if p.json()["data"].get("status") == "executed"
        )
        duplicate = (
            await send(client, await open_chat(client, auth), auth, command)
        ).json()
        assert duplicate["data"]["code"] == "PAYROLL_ALREADY_PAID"
    else:
        paid = await client.post(decision_url(draft_id), headers=auth, json=decision)
        assert paid.json()["data"]["status"] == "executed", paid.json()
        result = paid.json()

    replay = await client.post(decision_url(draft_id), headers=auth, json=decision)
    assert replay.json() == result
    await verify_balances(paid=True)


async def test_payroll_selects_one_employee_and_blocks_overlap(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    await send(client, chat, auth, "Хочу выплатить зарплату с первого счёта")
    chosen = (await send(client, chat, auth, "Сотрудник 3")).json()
    assert chosen["kind"] == "draft", chosen
    data = chosen["data"]
    assert data["recipientName"] == "Анна Демова"
    assert data["amount"] == "750.00"
    draft_id = data["draftId"]
    paid = await client.post(
        decision_url(draft_id),
        headers=auth,
        json={
            "actionId": str(uuid4()),
            "decision": "confirm",
            "version": data["version"],
            "channel": "WEB",
            **await sms_proof(client, auth, draft_id),
        },
    )
    assert paid.json()["data"]["status"] == "executed", paid.json()
    async with app.state.sessions() as session:
        owner = 2000000020
        config = demo_configuration(await session.get(Client, owner))
        assert config is not None
        for row in config.payroll:
            account = await session.get(Account, (owner, row.iban))
            assert account is not None
            assert account.balance == (Decimal(750) if row.name == "Анна Демова" else 0)

    for selection in ("Сотрудник 3", "Всем сотрудникам"):
        other = await open_chat(client, auth)
        await send(client, other, auth, "Хочу выплатить зарплату с первого счёта")
        repeated = (await send(client, other, auth, selection)).json()
        assert repeated["data"]["code"] == "PAYROLL_ALREADY_PAID"
        fresh = (await send(client, other, auth, "Сотрудник 1")).json()
        assert fresh["kind"] == "draft"
        assert fresh["data"]["amount"] == "900.00"
