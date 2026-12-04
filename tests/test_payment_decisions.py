import asyncio
import json
from collections.abc import Callable
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from app.core import get_settings
from app.local_chat import LocalChat
from app.main import app
from app.models import (
    BankWriteReceipt,
    Document,
    PaymentDecision,
    PaymentSmsChallenge,
    TraceEvent,
)
from app.payment_sms import challenge_code
from sqlalchemy import func, select
from test_payment_drafts import FIRST_ACCOUNT, open_chat, send


async def draft(client: httpx.AsyncClient, auth: dict[str, str]) -> tuple[str, str]:
    chat = await open_chat(client, auth)
    await send(client, chat, auth, "Найди последнюю оплату ООО Альфа за ноябрь 2026")
    await send(client, chat, auth, "Подготовь платёж на 1 000 BYN по тому же договору")
    card = await send(client, chat, auth, "С первого счёта")
    return chat, str(card.json()["data"]["draftId"])


def decision_url(draft_id: str) -> str:
    return f"/bubi/v1/drafts/{draft_id}/decision"


async def sms_proof(
    client: httpx.AsyncClient, auth: dict[str, str], draft_id: str, version: int = 1
) -> dict[str, str]:
    response = await client.post(
        f"/bubi/v1/drafts/{draft_id}/sms", headers=auth, json={"version": version}
    )
    assert response.status_code == 200, response.json()
    data = response.json()
    assert data["maskedPhone"] == "•••• 0138"
    assert "code" not in data
    async with app.state.sessions() as session:
        challenge = await session.get(PaymentSmsChallenge, UUID(data["challengeId"]))
        assert challenge is not None
        return {"challengeId": data["challengeId"], "code": challenge_code(challenge)}


@pytest.mark.parametrize(
    ("wording", "model_available"),
    [
        ("повторно подготовь платеж тоже на 1000 бун и по тому же договору", True),
        ("Сделай ровно как в прошлый раз", True),
        ("повторно подготовь платеж тоже на 1000 бун и по тому же договору", False),
    ],
)
async def test_repetition_reuses_the_executed_payment_in_the_same_chat(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    wording: str,
    model_available: bool,
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    old = (await client.get(chat, headers=auth)).json()["activeDraft"]
    executed = await client.post(
        decision_url(draft_id),
        headers=auth,
        json={
            "actionId": str(uuid4()),
            "version": 1,
            "decision": "confirm",
            "channel": "WEB",
            **await sms_proof(client, auth, draft_id),
        },
    )
    assert executed.status_code == 200
    payment = executed.json()["data"]
    assert payment["status"] == "executed"

    requests = 0

    def classify(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        body = json.loads(request.content)
        assert (
            "Исполненный платёж в этом диалоге: есть" in body["messages"][0]["content"]
        )
        prompt = body["messages"][-1]["content"]
        if "1000 бун" in wording:
            assert "1000 бун" not in prompt
            assert all(
                word in prompt for word in ("повторить", "подготовить", "платёж")
            )
        else:
            assert wording in prompt
        assert old["payerAccount"] not in request.content.decode()
        assert old["recipientAccount"] not in request.content.decode()
        assert str(payment["documentId"]) not in request.content.decode()
        if not model_available:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"category":"repeat","text":""}'}}]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(classify)) as local:
        app.state.chat_model = LocalChat(local, "http://localhost:1234/v1", "test")
        repeated = (await send(client, chat, auth, wording)).json()
        app.state.chat_model = None
    assert requests == 1
    assert repeated["kind"] == "draft"
    card = repeated["data"]
    assert card["sourceDocumentId"] == payment["documentId"]
    assert card["draftId"] != draft_id and card["version"] == 1
    for field in ("amount", "currency", "payerAccount", "recipientAccount", "purpose"):
        assert card[field] == old[field]
    assert card["availableBalance"] == "23950.00"
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 3
        )
        route = await session.scalar(
            select(TraceEvent).where(
                TraceEvent.trace_id == UUID(repeated["traceId"]),
                TraceEvent.step == "chat.route",
            )
        )
        assert route is not None and route.outcome == (
            "model" if model_available else "fallback"
        )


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
        **await sms_proof(client, auth, draft_id),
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
        **await sms_proof(client, auth, draft_id),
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
    replay = {
        key: value for key, value in body.items() if key not in {"code", "challengeId"}
    }
    final = (await client.post(url, json=replay, headers=auth)).json()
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
    assert confirmed.status_code == 422
    assert confirmed.json()["data"]["code"] == "SMS_REQUIRED"
    history = (await client.get(new_chat, headers=auth)).json()
    assert history["activeDraft"]["draftId"] == new_draft
    assert not any(m["kind"] == "payment_status" for m in history["messages"])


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
            **await sms_proof(client, auth, draft_id),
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


async def test_sms_rejects_wrong_and_stale_codes(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    sms_url = f"/bubi/v1/drafts/{draft_id}/sms"
    forbidden = await client.post(
        sms_url, headers=headers(2000000022), json={"version": 1}
    )
    assert forbidden.status_code == 404
    proof = await sms_proof(client, auth, draft_id)
    body = {
        "actionId": str(uuid4()),
        "version": 1,
        "decision": "confirm",
        "channel": "WEB",
    }
    cooldown = await client.post(sms_url, headers=auth, json={"version": 1})
    assert cooldown.status_code == 429
    wrong_code = f"{(int(proof['code']) + 1) % 1_000_000:06d}"
    for attempt in range(5):
        wrong = await client.post(
            decision_url(draft_id),
            headers=auth,
            json={**body, **proof, "code": wrong_code},
        )
        assert wrong.status_code == (429 if attempt == 4 else 400)
    locked = await client.post(
        decision_url(draft_id), headers=auth, json={**body, **proof}
    )
    assert locked.json()["data"]["code"] == "SMS_LIMIT"
    assert (await send(client, chat, auth, "Измени сумму на 1 100 BYN")).json()["data"][
        "version"
    ] == 2
    stale = await client.post(
        decision_url(draft_id), headers=auth, json={**body, **proof}
    )
    assert stale.status_code == 409
    wrong_version = await client.post(
        decision_url(draft_id), headers=auth, json={**body, **proof, "version": 2}
    )
    assert wrong_version.status_code == 410
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )


async def test_sms_resend_and_expiration(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta

    from app import payment_sms

    auth = headers()
    _, draft_id = await draft(client, auth)
    first = await sms_proof(client, auth, draft_id)
    monkeypatch.setattr(payment_sms, "RESEND", timedelta(0))
    second = await sms_proof(client, auth, draft_id)
    assert first["challengeId"] != second["challengeId"]
    decision = {
        "actionId": str(uuid4()),
        "version": 1,
        "decision": "confirm",
        "channel": "WEB",
    }
    superseded = await client.post(
        decision_url(draft_id), headers=auth, json={**decision, **first}
    )
    assert superseded.status_code == 410
    async with app.state.sessions.begin() as session:
        challenge = await session.get(PaymentSmsChallenge, UUID(second["challengeId"]))
        assert challenge is not None
        challenge.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    expired = await client.post(
        decision_url(draft_id), headers=auth, json={**decision, **second}
    )
    assert expired.status_code == 410
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )


@pytest.mark.parametrize(
    ("text", "amount", "needs_currency"),
    [
        ("переведи альфа 500 Бунов", "500.00", False),
        ("перевод альфа 500", "500.00", True),
        ("подготовь 1000 бунов альфе", "1000.00", False),
    ],
)
async def test_direct_transfer_creates_draft_and_requires_sms(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]],
    text: str, amount: str, needs_currency: bool,
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    initial = (await send(client, chat, auth, text)).json()
    if needs_currency:
        assert initial["data"]["missing"] == ["currency"]
        assert "500 BYN" in initial["text"]
        initial = (await send(client, chat, auth, "BYN")).json()
    assert initial["data"]["missing"] == ["purpose"]
    await send(client, chat, auth, "Назначение: Оплата по счёту")
    reply = (await send(client, chat, auth, "С первого счёта")).json()
    assert reply["kind"] == "draft"
    assert "confirm" in reply["actions"]
    card = reply["data"]
    assert card["amount"] == amount
    assert card["recipientName"] == "ООО Альфа"
    assert card["sourceDocumentId"] is None
    await sms_proof(client, auth, card["draftId"])
    async with app.state.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(BankWriteReceipt)) == 0


async def test_new_invoice_payment_uses_directory_without_previous_document(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    initial = (await send(client, chat, auth, "Хочу оплатить счёт")).json()
    assert initial["data"]["missing"] == ["recipient", "amount"]
    followup = (await send(client, chat, auth, "ооо альфа 67 бунов")).json()
    assert followup["data"]["missing"] == ["purpose"]
    await send(client, chat, auth, "Назначение: Оплата по новому счёту")
    ready = (await send(client, chat, auth, "С первого счёта")).json()
    assert ready["kind"] == "draft", ready
    card = ready["data"]
    assert card["amount"] == "67.00"
    assert card["recipientName"] == "ООО Альфа"
    assert card["sourceDocumentId"] is None
    draft_id = card["draftId"]
    confirmed = await client.post(
        decision_url(draft_id),
        headers=auth,
        json={
            "actionId": str(uuid4()),
            "decision": "confirm",
            "version": card["version"],
            "channel": "WEB",
            **await sms_proof(client, auth, draft_id),
        },
    )
    assert confirmed.json()["data"]["status"] == "executed", confirmed.json()
    operations = await client.get("/bubi/v1/operations", headers=auth)
    assert operations.status_code == 200
    executed = operations.json()[0]
    assert executed["documentId"] == confirmed.json()["data"]["documentId"]
    assert executed["amount"] == card["amount"]


async def test_new_invoice_clarifies_currency_and_unknown_recipient(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    await send(client, chat, auth, "Хочу оплатить счёт")
    unknown = (await send(client, chat, auth, "Сочный вареник 20 бун")).json()
    assert unknown["data"]["missing"] == ["recipient"]
    assert "справочнике" in unknown["text"]
    assert "период" not in unknown["text"]
    unknown_unp = (await send(client, chat, auth, "УНП: 193834346")).json()
    assert unknown_unp["data"]["missing"] == ["recipient"]
    assert "период" not in unknown_unp["text"]

    amount = (await send(client, chat, auth, "альфа 1000")).json()
    assert amount["data"]["missing"] == ["currency"]
    assert "1000 BYN" in amount["text"]
    purpose = (await send(client, chat, auth, "BYN")).json()
    assert purpose["data"]["missing"] == ["purpose"]
    await send(client, chat, auth, "Назначение: Оплата по новому счёту")
    ready = (await send(client, chat, auth, "С первого счёта")).json()
    assert ready["kind"] == "draft"
    assert ready["data"]["recipientName"] == "ООО Альфа"
    assert ready["data"]["amount"] == "1000.00"


@pytest.mark.parametrize(
    "question",
    [
        "когда я последний раз платил по ооо альфа и сколько",
        "Сколько я заплатила Альфе в последний раз?",
    ],
)
async def test_last_payment_question_switches_from_new_invoice_to_history(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]], question: str
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    initial = (await send(client, chat, auth, "Хочу оплатить счёт")).json()
    assert initial["data"]["missing"] == ["recipient", "amount"]
    found = (await send(client, chat, auth, question)).json()
    assert found["kind"] == "search_result", found
    assert len(found["data"]["items"]) == 1
    item = found["data"]["items"][0]
    assert item["documentId"] == 20095193
    assert item["amount"] == "840.50"
    assert item["date"] == "2026-11-12"
