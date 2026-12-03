from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

import httpx
import pytest

from app import forecast
from app.conversation_schemas import Message
from app.forecast_input import MINSK
from app.main import app

BASE = "/bubi/v1/conversations"
FIRST_ACCOUNT = "BY02BPSB30121962750139330010"
LOW_ACCOUNT = "BY02BPSB30121962750139330011"


@pytest.fixture(autouse=True)
def forecast_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        forecast, "now_minsk", lambda: datetime(2026, 12, 1, 12, tzinfo=MINSK)
    )


async def chat_path(client: httpx.AsyncClient, auth: dict[str, str]) -> str:
    created = await client.post(BASE, json={}, headers=auth)
    assert created.status_code == 201
    return f"{BASE}/{created.json()['conversationId']}"


async def send(
    client: httpx.AsyncClient,
    chat: str,
    auth: dict[str, str],
    text: str,
    channel: str = "WEB",
) -> Message:
    response = await client.post(
        f"{chat}/messages",
        json={"clientMessageId": str(uuid4()), "text": text, "channel": channel},
        headers=auth,
    )
    assert response.status_code == 200
    return Message.model_validate(response.json())


async def test_forecast_uses_current_draft_and_user_rent_once(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    draft = await send(
        client,
        chat,
        auth,
        "Найди последнюю оплату ООО Альфа и подготовь 1000 BYN по тому же договору с первого счёта",
    )
    assert draft.kind == "draft"
    question = await send(client, chat, auth, "Хватит ли денег на оплату и аренду?")
    assert question.data["missing"] == ["until"]
    reply = await send(
        client, chat, auth, "До 05.12.2026, аренда 900 BYN 5 декабря", "IOS"
    )
    assert reply.kind == "forecast", reply.text
    data = forecast.ForecastData.model_validate(reply.data)
    assert data.model_dump(mode="json")["remaining"] == "23050.00"
    assert data.model_dump(mode="json")["balance"] == "24950.00"
    assert [line.model_dump(mode="json")["amount"] for line in data.items] == [
        "1000.00",
        "900.00",
    ]
    assert [line.source for line in data.items] == [draft.data["draftId"], "user"]
    assert [line.date.isoformat() for line in data.items] == [
        "2026-12-01",
        "2026-12-05",
    ]
    assert data.commission is None and data.firstDeficit is None

    read = await client.get(chat, headers=auth)
    assert read.json()["messages"][-1] == reply.model_dump(mode="json")
    assert read.json()["activeDraft"]["draftId"] == draft.data["draftId"]
    bank = await client.get(f"/api/v1/accounts/{FIRST_ACCOUNT}/balance", headers=auth)
    assert bank.json()["balance"] == "24950.00"


async def test_first_deficit_and_income_variant(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers(2000000022)
    chat = await chat_path(client, auth)
    reply = await send(
        client,
        chat,
        auth,
        f"Прогноз по счёту {LOW_ACCOUNT} до 05.12.2026. "
        "Платёж 100 BYN сегодня, поступление 120 BYN 03.12.2026.",
    )
    assert reply.kind == "forecast", reply.text
    assert reply.data["balance"] == "18.00"
    assert reply.data["remaining"] == "-82.00"
    assert reply.data["firstDeficit"] == {"date": "2026-12-01", "amount": "82.00"}
    income = reply.data["incomeScenario"]
    assert isinstance(income, dict)
    assert income["remaining"] == "38.00"
    assert income["firstDeficit"] == reply.data["firstDeficit"]


async def test_calculates_rent_before_choosing_account_for_draft(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    await send(client, chat, auth, "Хочу оплатить счёт")
    await send(client, chat, auth, "Бета 1000 бун")
    pending = await send(client, chat, auth, "Назначение: оплата по счёту")
    assert pending.data["missing"] == ["payerAccount"]

    preview = await send(
        client,
        chat,
        auth,
        "мне завтра платить еще 900 бун за аренду, хватит ли мне денег на счету или я уйду в минус ?",
    )
    assert preview.kind == "clarification", preview.text
    assert FIRST_ACCOUNT in preview.data["accounts"]
    assert f"{FIRST_ACCOUNT} — остаток 23050.00 BYN" in preview.text
    assert "аренда 900.00 BYN" in preview.text
    assert "платёж 1000.00 BYN" in preview.text
    assert (await client.get(chat, headers=auth)).json()["activeDraft"] is None

    draft = await send(client, chat, auth, FIRST_ACCOUNT)
    assert draft.kind == "draft", draft.text
    assert draft.data["amount"] == "1000.00"
    assert draft.data["payerAccount"] == FIRST_ACCOUNT


async def test_missing_expense_correction_and_paid_document_exclusion(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    reply = await send(
        client,
        chat,
        auth,
        "Прогноз до 05.12.2026 по первому счёту. Платёж по документу 20095192, аренда.",
    )
    assert reply.kind == "forecast", reply.text
    assert reply.data["items"] == []
    assert reply.data["remaining"] == "24950.00"
    assert reply.data["unknownExpenses"] == [
        "Аренда: укажите положительную сумму и дату."
    ]
    filled = await send(client, chat, auth, "900.50 BYN 5 декабря")
    assert filled.kind == "forecast", filled.text
    assert filled.data["remaining"] == "24049.50"
    assert filled.data["unknownExpenses"] == []


async def test_rent_and_payments_remain_visible_after_account_and_date(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    await send(client, chat, auth, "Хватит ли денег на оплату и аренду?")
    await send(client, chat, auth, FIRST_ACCOUNT)
    preview = await send(client, chat, auth, "28.03.2027")
    assert preview.kind == "forecast", preview.text
    assert preview.text.startswith("Предварительный прогноз")
    assert len(preview.data["unknownExpenses"]) == 2
    assert preview.data["commission"] is None
    assert "Аренда" in preview.text and "Платёж" in preview.text
    completed = await send(
        client, chat, auth,
        "Платёж 100 BYN завтра, дополнительный платёж 50 BYN завтра, аренда 900 BYN 28.03.2027",
    )
    assert completed.kind == "forecast", completed.text
    assert completed.data["remaining"] == "23900.00"
    assert completed.data["unknownExpenses"] == []


async def test_estimate_and_out_of_period_expenses(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    reply = await send(
        client,
        chat,
        auth,
        "Прогноз до 05.12.2026 по первому счёту. "
        "Платёж по документу 20095192 как оценку на 03.12.2026. "
        "Аренда 900 BYN 06.12.2026. Налог 250 USD 05.12.2026.",
    )
    assert reply.kind == "forecast", reply.text
    assert reply.data["remaining"] == "23700.00"
    assert reply.data["items"] == [
        {
            "date": "2026-12-03",
            "amount": "1250.00",
            "source": "document:20095192",
            "label": "Платёж",
            "estimated": True,
        }
    ]
    assert reply.data["unknownExpenses"] == [
        "Налоги: валюта отличается от валюты счёта. Укажите сумму в валюте счёта."
    ]


async def test_conflicting_expenses_of_one_category_require_clarification(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)
    reply = await send(
        client,
        chat,
        auth,
        "Прогноз до 10.12.2026 по первому счёту. "
        "Аренда 900 BYN 05.12.2026, аренда 800 BYN 10.12.2026.",
    )
    assert reply.kind == "clarification"
    assert reply.data["missing"] == ["expenses"]


async def test_balance_failure_preserves_entered_obligations(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat = await chat_path(client, auth)

    def unavailable(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == f"/api/v1/accounts/{FIRST_ACCOUNT}/balance"
        return httpx.Response(503)

    original = app.state.bank_http
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unavailable),
        base_url="http://bank",
    ) as bank:
        app.state.bank_http = bank
        try:
            failed = await send(
                client,
                chat,
                auth,
                f"Прогноз по счёту {FIRST_ACCOUNT} до 05.12.2026. Аренда 900 BYN 05.12.2026.",
            )
        finally:
            app.state.bank_http = original
    assert failed.data == {"code": "BANK_READ_FAILED", "step": "balance"}
    retry = await send(client, chat, auth, "Повтори запрос")
    assert retry.kind == "forecast", retry.text
    assert retry.data["remaining"] == "24050.00"


async def test_selected_account_must_belong_to_the_session(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers(2000000022)
    chat = await chat_path(client, auth)
    rejected = await send(
        client,
        chat,
        auth,
        "Прогноз по счёту BY03BPSB30121692710539330020 на сегодня. Платёж 100 BYN.",
    )
    assert rejected.kind == "clarification"
    assert rejected.data["missing"] == ["account"]
    corrected = await send(client, chat, auth, f"По счёту {LOW_ACCOUNT} до сегодня.")
    assert corrected.kind == "forecast", corrected.text
    assert corrected.data["remaining"] == "-82.00"
