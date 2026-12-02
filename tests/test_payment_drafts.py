import sys
from collections.abc import Callable
from types import ModuleType, SimpleNamespace
from typing import Self
from uuid import uuid4

import httpx
import pytest

from app.gemini_check import DemoExtraction, check_gemini
from app.main import app

BASE = "/bubi/v1/conversations"
FIRST_ACCOUNT = "BY02BPSB30121962750139330010"


async def open_chat(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    result = await client.post(BASE, json={}, headers=headers)
    assert result.status_code == 201
    return f"{BASE}/{result.json()['conversationId']}"


async def send(
    client: httpx.AsyncClient,
    chat: str,
    headers: dict[str, str],
    text: str,
    channel: str = "WEB",
) -> httpx.Response:
    result = await client.post(
        f"{chat}/messages",
        headers=headers,
        json={
            "clientMessageId": str(uuid4()),
            "text": text,
            "channel": channel,
        },
    )
    assert result.status_code == 200
    return result


async def test_find_draft_edit_and_restore(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    first = await send(
        client, chat, auth, "Найди последнюю оплату ООО Альфа за ноябрь 2026"
    )
    assert first.json()["kind"] == "search_result"
    item = first.json()["data"]["items"][0]
    assert (item["documentId"], item["date"], item["amount"]) == (
        20095193,
        "2026-11-12",
        "840.50",
    )
    assert "Доплата" in item["purpose"]
    pending = await send(
        client, chat, auth, "Подготовь платёж на 1 000 BYN по тому же договору"
    )
    assert pending.json()["data"]["missing"] == ["payerAccount"]
    created = await send(client, chat, auth, "С первого счёта", "IOS")
    assert created.json()["kind"] == "draft", created.text
    assert created.json()["actions"][:2] == ["confirm", "cancel"]
    card = created.json()["data"]
    assert card["version"] == 1 and card["amount"] == "1000.00"
    assert card["sourceDocumentId"] == 20095193
    assert card["payerAccount"] == FIRST_ACCOUNT
    assert card["recipientAccount"] == "BY02BPSB30121962750139330000"
    assert card["purpose"] == "Оплата по договору № 12"
    assert card["status"] == "pending_confirmation"
    assert card["commission"] is None and card["simulation"]

    incomplete_edit = await send(client, chat, auth, "Измени сумму")
    assert incomplete_edit.json()["data"]["missing"] == ["amount"]
    assert (await client.get(chat, headers=auth)).json()["activeDraft"] == card
    edited = await send(client, chat, auth, "1 100 BYN")
    updated = edited.json()["data"]
    assert updated["draftId"] == card["draftId"]
    assert updated["version"] == 2 and updated["amount"] == "1100.00"
    again = await send(client, chat, auth, "Измени сумму на 1 100 BYN")
    assert again.json()["data"]["version"] == 2
    history = await client.get(chat, headers=auth)
    assert history.json()["activeDraft"] == updated

    repeated_search = await send(client, chat, auth, "Найди последнюю оплату ООО Альфа")
    assert repeated_search.json()["data"]["items"][0]["amount"] == "840.50"
    balance = await client.get(
        f"/api/v1/accounts/{FIRST_ACCOUNT}/balance", headers=auth
    )
    assert balance.json()["balance"] == "24950.00"


async def test_ambiguous_history_missing_purpose_and_balance(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    result = await send(client, chat, auth, "Подготовь платёж Альфе")
    assert result.json()["data"]["missing"] == ["documentId"]
    assert [item["documentId"] for item in result.json()["data"]["items"]] == [
        20095193,
        20095192,
    ]
    result = await send(client, chat, auth, "20095193")
    assert result.json()["data"]["missing"] == ["amount"]
    result = await send(client, chat, auth, "-500 BYN")
    assert result.json()["data"]["missing"] == ["amount"]
    result = await send(client, chat, auth, "30000 BYN")
    assert result.json()["data"]["missing"] == ["purpose"]
    result = await send(client, chat, auth, "Назначение: Оплата за поставку")
    assert result.json()["data"]["missing"] == ["payerAccount"]
    result = await send(client, chat, auth, "с первого счёта")
    assert result.json()["data"]["deficit"] == "5050.00"
    assert (await client.get(chat, headers=auth)).json()["activeDraft"] is None


async def test_empty_history_and_period_correction(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)
    result = await send(
        client, chat, auth, "Найди последнюю оплату Альфе за 01.10.2026"
    )
    assert result.json()["data"]["missing"] == ["period", "recipient"]
    result = await send(client, chat, auth, "за 12.11.2026")
    assert result.json()["kind"] == "search_result"
    assert result.json()["data"]["items"][0]["documentId"] == 20095193


async def test_failed_bank_read_is_saved_as_chat_error(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth = headers()
    chat = await open_chat(client, auth)

    def unavailable(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/v1/clients/2000000020/documents"
        return httpx.Response(503, json={"detail": "Unavailable"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unavailable), base_url="http://bank"
    ) as bank:
        monkeypatch.setattr(app.state, "bank_http", bank)
        failed = await send(client, chat, auth, "Найди последнюю оплату Альфе")
    assert failed.json()["kind"] == "error"
    assert failed.json()["data"] == {"code": "BANK_READ_FAILED", "step": "documents"}


async def test_gemini_uses_only_the_fixed_demo_example(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def generate_content(**request: object) -> SimpleNamespace:
        assert "Орбита" in str(request["contents"])
        assert request["model"] == "test-model"
        config = request["config"]
        assert isinstance(config, SimpleNamespace)
        assert config.response_schema is DemoExtraction
        return SimpleNamespace(
            text='{"intent":"draft","amount":"125.30","currency":"BYN","recipient":"Орбита","period":null}'
        )

    class AsyncGemini:
        models = SimpleNamespace(generate_content=generate_content)

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *exceptions: object) -> None:
            pass

    google = ModuleType("google")
    genai = ModuleType("google.genai")
    genai.__dict__.update(
        Client=lambda **options: SimpleNamespace(aio=AsyncGemini()),
        types=SimpleNamespace(GenerateContentConfig=SimpleNamespace),
    )
    google.__dict__["genai"] = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)

    result = await check_gemini("test-key", "test-model")
    assert result.amount == "125.30"
    assert result.recipient == "Орбита"
