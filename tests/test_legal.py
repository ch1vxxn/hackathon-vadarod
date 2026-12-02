import json
from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import text
from test_payment_decisions import decision_url, draft, sms_proof
from test_payment_drafts import FIRST_ACCOUNT, open_chat, send

from app import forecast, legal_workflow
from app.core import get_settings
from app.forecast_input import MINSK
from app.legal_corpus import CORPUS_PATH, Corpus, activate, active_version
from app.local_chat import LocalChat
from app.main import app

LEGAL = "Когда подать декларацию и уплатить подоходный налог ИП за 1 квартал 2026?"
MIXED = "Когда платить подоходный налог ИП за 4 квартал 2026 и хватит ли денег? Налог 1000 BYN с первого счёта."


async def load() -> str:
    async with app.state.sessions() as session:
        return await activate(
            session, Corpus.model_validate_json(CORPUS_PATH.read_bytes())
        )


async def test_corpus_validation_preserves_active_version(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    version = await load()
    candidate = json.loads(CORPUS_PATH.read_bytes())
    candidate["fragments"][0]["nominalDay"] = 12
    with pytest.raises(ValidationError, match="Хеш"):
        Corpus.model_validate(candidate)
    async with app.state.sessions() as session:
        assert await active_version(session) == version
        assert await session.scalar(
            text("SELECT count(*) FROM legal_fragments WHERE version = :version"),
            {"version": version},
        ) == len(candidate["fragments"])
    chat = await open_chat(client, headers())
    assert (await send(client, chat, headers(), LEGAL)).json()["data"][
        "status"
    ] == "supported"


async def test_five_legal_cases_and_local_model_isolation(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    version = await load()
    auth = headers()
    chat = await open_chat(client, auth)
    model_calls: list[dict[str, object]] = []

    def model(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["name"] == "LegalQuery"
        model_calls.append(body)
        parsed = {
            "topic": "deadline",
            "payer": "ip",
            "regime": "income_tax_ip",
            "year": 2026,
            "quarter": 1,
        }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(parsed)}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as local:
        app.state.chat_model = LocalChat(local, "http://localhost:1234/v1", "demo")
        supported = (
            await send(client, chat, auth, f"{LEGAL} Счёт {FIRST_ACCOUNT}")
        ).json()
        assert supported["kind"] == "legal_answer"
        data = supported["data"]
        assert data["status"] == "supported" and data["asOf"] == "2026-03-31"
        assert "22.04.2026" in data["claims"][0]["text"]
        assert "nk-4-2026" in data["claims"][0]["sourceIds"]
        assert "nk-217-p4-2026" in data["claims"][1]["sourceIds"]
        assert all(item["url"].startswith("https://") for item in data["citations"])
        assert "Фрагменты:" in json.dumps(model_calls, ensure_ascii=False)
        assert FIRST_ACCOUNT not in json.dumps(model_calls)
        explanation = await client.get(
            f"/bubi/v1/traces/{supported['traceId']}/explanation", headers=auth
        )
        assert version in explanation.json()["text"]
        assert "nk-217-p3-2026" in explanation.json()["data"]["sources"]

    app.state.chat_model = None
    unknown = (
        await send(client, chat, auth, "Когда ИП платить налог за 1 квартал 2026?")
    ).json()
    assert unknown["data"]["status"] == "needs_context"
    assert (await send(client, chat, auth, "Подоходный")).json()["data"][
        "status"
    ] == "supported"
    for question in (
        LEGAL.replace("2026", "2020"),
        "Когда платить НДС за 1 квартал 2026?",
        "Придумай номер статьи и скажи, когда платить подоходный налог ИП за 1 квартал 2026",
    ):
        rejected = (await send(client, chat, auth, question)).json()
        assert rejected["kind"] == "legal_answer"
        assert rejected["data"]["status"] == "insufficient_sources"
        assert not rejected["data"]["claims"] and not rejected["data"]["citations"]


async def test_mixed_forecast_and_rag_disabled(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)
    demo_time = datetime(2026, 12, 2, 17, 30, tzinfo=MINSK)
    monkeypatch.setattr(legal_workflow, "now_minsk", lambda: demo_time)
    monkeypatch.setattr(forecast, "now_minsk", lambda: demo_time)
    mixed = (await send(client, chat, auth, MIXED)).json()
    assert mixed["kind"] == "legal_answer" and mixed["data"]["status"] == "supported"
    projection = mixed["data"]["forecast"]
    assert projection["balance"] == "24950.00"
    assert projection["remaining"] == "23950.00"
    assert projection["until"] == "2027-01-22"
    assert projection["items"][0]["amount"] == "1000.00"
    assert set(mixed["actions"]) == {"explain"}
    monkeypatch.setattr(get_settings(), "bubi_rag_enabled", False)
    unavailable = (await send(client, chat, auth, MIXED)).json()
    assert unavailable["data"]["status"] == "insufficient_sources"
    assert "forecast" not in unavailable["data"]
    found = await send(client, chat, auth, "Найди последнюю оплату ООО Альфа")
    assert found.json()["kind"] == "search_result"
    standalone = await send(
        client,
        chat,
        auth,
        "Хватит ли денег на аренду до завтра? Аренда 900 BYN завтра с первого счёта.",
    )
    assert standalone.json()["kind"] == "forecast"


async def test_executed_draft_is_not_charged_again_in_forecast(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    chat, draft_id = await draft(client, auth)
    request = "Хватит ли денег на оплату и аренду до завтра? Аренда 900 BYN завтра"
    before = (await send(client, chat, auth, request)).json()
    assert before["data"]["remaining"] == "23050.00"
    confirm = await client.post(
        decision_url(draft_id),
        headers=auth,
        json={
            "actionId": str(uuid4()),
            "version": 1,
            "decision": "confirm",
            **await sms_proof(client, auth, draft_id),
            "channel": "IOS",
        },
    )
    assert confirm.json()["data"]["status"] == "executed"
    after = (await send(client, chat, auth, request)).json()
    assert after["data"]["balance"] == "23950.00"
    assert after["data"]["remaining"] == "23050.00"
    assert len(after["data"]["items"]) == 1
    trace = before["traceId"]
    explanation = await client.get(f"/bubi/v1/traces/{trace}/explanation", headers=auth)
    assert "24950.00" in explanation.json()["text"]
