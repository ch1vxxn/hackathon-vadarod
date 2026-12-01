import asyncio
from collections.abc import Callable
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select
from test_payment_drafts import FIRST_ACCOUNT, open_chat, send

from app.core import get_settings
from app.main import app
from app.models import BankWriteReceipt, Document, PaymentDecision, TraceEvent


async def draft(client: httpx.AsyncClient, auth: dict[str, str]) -> tuple[str, str]:
    chat = await open_chat(client, auth)
    await send(client, chat, auth, "Найди последнюю оплату ООО Альфа за ноябрь 2026")
    await send(client, chat, auth, "Подготовь платёж на 1 000 BYN по тому же договору")
    card = await send(client, chat, auth, "С первого счёта")
    return chat, str(card.json()["data"]["draftId"])


def decision_url(draft_id: str) -> str:
    return f"/bubi/v1/drafts/{draft_id}/decision"


async def test_two_channels_confirm_one_version(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    url = decision_url(draft_id)
    web_body = {
        "actionId": str(uuid4()),
        "version": 1,
        "decision": "confirm",
        "channel": "WEB",
    }
    ios_body = {**web_body, "actionId": str(uuid4()), "channel": "IOS"}
    web, ios = await asyncio.gather(
        client.post(url, json=web_body, headers=auth),
        client.post(url, json=ios_body, headers=auth),
    )
    assert sorted((web.status_code, ios.status_code)) == [200, 409]
    winner, loser, body = (
        (web, ios, web_body) if web.status_code == 200 else (ios, web, ios_body)
    )
    assert winner.json()["data"]["status"] == "executed"
    assert loser.json()["data"]["currentDraft"]["version"] == 1
    assert (await client.post(url, json=body, headers=auth)).json() == winner.json()
    assert (
        await client.post(url, json=body, headers=headers(2000000022))
    ).status_code == 404
    assert (
        await client.post(url, json={**body, "version": 2}, headers=auth)
    ).status_code == 409
    history = (await client.get(chat, headers=auth)).json()
    assert history["activeDraft"] is None
    assert [m for m in history["messages"] if m["kind"] == "payment_status"] == [
        winner.json()
    ]
    balance = await client.get(
        f"/api/v1/accounts/{FIRST_ACCOUNT}/balance", headers=auth
    )
    assert balance.json()["balance"] == "23950.00"
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 3
        )
        assert (
            await session.scalar(select(func.count()).select_from(PaymentDecision)) == 1
        )
        source = await session.get(Document, 20095193)
        assert source is not None and source.amount == Decimal("840.50")


@pytest.mark.parametrize("fault", ["drop_create", "drop_sign"])
async def test_recovers_committed_bank_step(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    monkeypatch.setattr(get_settings(), "bubi_demo_fault", fault)
    body = {
        "actionId": str(uuid4()),
        "version": 1,
        "decision": "confirm",
        "channel": "WEB",
    }
    url = decision_url(draft_id)
    first = (await client.post(url, json=body, headers=auth)).json()
    assert first["data"]["status"] == "processing"
    assert "retry" in first["actions"]
    assert (await client.get(chat, headers=auth)).json()["messages"][-1] == first
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(PaymentDecision)) == 1
        )
    final = (await client.post(url, json=body, headers=auth)).json()
    assert final["data"]["status"] == "executed"
    assert first["traceId"] == final["traceId"]
    assert first["messageId"] == final["messageId"]
    balance = await client.get(
        f"/api/v1/accounts/{FIRST_ACCOUNT}/balance", headers=auth
    )
    assert balance.json()["balance"] == "23950.00"
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 3
        )
        events = (
            await session.scalars(
                select(TraceEvent)
                .where(TraceEvent.trace_id == UUID(final["traceId"]))
                .order_by(TraceEvent.id)
            )
        ).all()
        assert events[0].step == "payment.decision"
        assert sum(row.outcome == "unavailable" for row in events) == 1


async def test_text_requires_card_context_and_cancellation_never_writes(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    request = {
        "text": "да",
        "channel": "IOS",
        "draftRef": {"draftId": draft_id, "version": 1},
    }
    for body in (
        {"text": "да", "channel": "WEB"},
        {**request, "inputMode": "voice"},
    ):
        response = await client.post(
            f"{chat}/messages",
            headers=auth,
            json={**body, "clientMessageId": str(uuid4())},
        )
        assert response.json()["kind"] == "clarification"
    revised = await send(client, chat, auth, "Измени сумму на 1 100 BYN")
    assert revised.json()["data"]["version"] == 2
    stale = await client.post(
        f"{chat}/messages",
        headers=auth,
        json={**request, "clientMessageId": str(uuid4())},
    )
    assert stale.status_code == 409
    assert stale.json()["data"]["currentDraft"]["version"] == 2
    cancelled = {
        **request,
        "text": "нет",
        "draftRef": {"draftId": draft_id, "version": 2},
        "clientMessageId": str(uuid4()),
    }
    first = await client.post(f"{chat}/messages", headers=auth, json=cancelled)
    second = await client.post(f"{chat}/messages", headers=auth, json=cancelled)
    assert first.json() == second.json()
    assert first.json()["data"]["status"] == "cancelled"
    bank = await client.post(
        "/api/v1/clients/2000000020/documents",
        headers=auth,
        json={
            "docType": "PAYDOCBY",
            "serviceType": "INTERNET_CLIENT",
            "customerCreatorId": 30700047,
        },
    )
    assert bank.status_code == 403
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )
    new_chat, new_draft = await draft(client, auth)
    confirmed = await client.post(
        f"{new_chat}/messages",
        headers=auth,
        json={
            **request,
            "clientMessageId": str(uuid4()),
            "draftRef": {"draftId": new_draft, "version": 1},
        },
    )
    assert confirmed.json()["data"]["status"] == "executed"
    messages = (await client.get(new_chat, headers=auth)).json()["messages"]
    assert messages[-2]["text"] == "да" and messages[-1] == confirmed.json()


async def test_bank_rejection_and_historical_explanation(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    forecast = await send(
        client,
        chat,
        auth,
        "Хватит ли денег на оплату и аренду до завтра? Аренда 900 BYN завтра",
    )
    assert forecast.json()["data"]["remaining"] == "23050.00"
    monkeypatch.setattr(get_settings(), "bubi_demo_fault", "reject_sign")
    response = await client.post(
        decision_url(draft_id),
        headers=auth,
        json={
            "actionId": str(uuid4()),
            "version": 1,
            "decision": "confirm",
            "channel": "WEB",
        },
    )
    assert response.json()["data"]["status"] == "rejected"
    balance = await client.get(
        f"/api/v1/accounts/{FIRST_ACCOUNT}/balance", headers=auth
    )
    assert balance.json()["balance"] == "24950.00"
    trace = forecast.json()["traceId"]
    path = f"/bubi/v1/traces/{trace}/explanation"
    explanation = await client.get(path, headers=auth)
    assert "23050.00" in explanation.json()["text"]
    assert "900.00" in explanation.json()["text"]
    assert (await client.get(path, headers=headers(2000000022))).status_code == 404
    why = await send(client, chat, auth, "Почему?")
    assert why.json()["kind"] == "explanation"
    assert why.json()["data"]["explainedTraceId"] == response.json()["traceId"]


async def test_bank_500_and_empty_search_have_actionable_explanations(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    monkeypatch.setattr(get_settings(), "bubi_demo_fault", "documents_500")
    failed = (await send(client, chat, auth, "Найди последнюю оплату ООО Альфа")).json()
    assert failed["kind"] == "error"
    why = await client.get(
        f"/bubi/v1/traces/{failed['traceId']}/explanation", headers=auth
    )
    assert "HTTP 500" in why.json()["text"]
    assert auth["Authorization"] not in why.text
    monkeypatch.setattr(get_settings(), "bubi_demo_fault", "")
    empty = (
        await send(
            client, chat, auth, "Найди последнюю оплату ООО Альфа за январь 2020"
        )
    ).json()
    assert empty["kind"] == "clarification"
    why = await client.get(
        f"/bubi/v1/traces/{empty['traceId']}/explanation", headers=auth
    )
    assert "2020-01-01" in why.json()["text"] and "другой период" in why.json()["text"]
