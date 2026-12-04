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
from app.legal_corpus import CORPUS_PATH, Corpus, _digest, activate, active_version
from app.local_chat import LocalChat
from app.main import app

LEGAL = "Когда подать декларацию и уплатить подоходный налог ИП за 1 квартал 2026?"
MIXED = "Когда платить подоходный налог ИП за 4 квартал 2026 и хватит ли денег? Налог 1000 BYN с первого счёта."


async def load() -> str:
    async with app.state.sessions() as session:
        return await activate(
            session, Corpus.model_validate_json(CORPUS_PATH.read_bytes())
        )


async def test_ip_legal_sources_and_contextual_followup(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)

    await send(client, chat, auth, "Хочу оплатить счёт")
    response = (await send(client, chat, auth, "могу ли я не платить налоги ?")).json()
    assert response["kind"] == "legal_answer"
    assert response["data"]["status"] == "needs_context"
    assert "режим" in response["text"]
    assert not response["data"]["citations"]
    for message, missing in (
        ("Подоходный налог", "деятельности"),
        ("Вид деятельности: розничная торговля", "период"),
        ("За 2 квартал 2026", "основания"),
    ):
        response = (await send(client, chat, auth, message)).json()
        assert response["data"]["status"] == "needs_context"
        assert missing in response["text"]
    response = (await send(client, chat, auth, "Льгот нет")).json()
    assert response["data"]["status"] == "supported"
    assert "500 000" in response["text"]
    assert "вычет" in response["text"]
    citations = response["data"]["citations"]
    assert any(item["locator"] == "ст. 209–211 НК" for item in citations)
    assert all(item["url"].startswith("https://nalog.gov.by/") for item in citations)
    followup = (await send(client, chat, auth, "согласно какому положению ?")).json()
    assert followup["kind"] == "legal_answer"
    assert followup["data"]["citations"] == citations
    assert (await client.get(chat, headers=auth)).json()["activeDraft"] is None


async def test_tax_consequences_keep_the_chat_topic_and_pending_payment(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        legal_workflow, "now_minsk", lambda: datetime(2026, 12, 3, 12, tzinfo=MINSK)
    )
    await load()
    auth = headers()
    chat = await open_chat(client, auth)

    pending = (await send(client, chat, auth, "Переведи Альфе 500 BYN")).json()
    assert pending["data"]["missing"] == ["purpose"]
    response = (await send(client, chat, auth, "я не хочу платить налоги")).json()
    assert response["kind"] == "legal_answer"
    assert "режим" in response["text"]

    reply = (await send(client, chat, auth, "а что будет если не заплачу")).json()
    assert reply["kind"] == "legal_answer"
    assert reply["data"]["status"] == "supported"
    assert "пени" in reply["text"]
    assert "взыскать" in reply["text"]
    citations = reply["data"]["citations"]
    assert {item["id"] for item in citations} == {
        "ip-tax-55-penalties",
        "ip-tax-61-recovery",
    }
    assert all(item["url"].startswith("https://pravo.by/") for item in citations)
    explanation = (
        await client.get(
            f"/bubi/v1/traces/{reply['traceId']}/explanation", headers=auth
        )
    ).json()
    assert "03.12.2026" in explanation["text"]
    assert explanation["data"]["citations"] == citations
    assert any("ст. 55" in label for label in explanation["data"]["sources"])
    sources = (await send(client, chat, auth, "Согласно какому положению?")).json()
    assert sources["data"]["citations"] == citations
    regime = (await send(client, chat, auth, "Подоходный налог")).json()
    assert "вид деятельности" in regime["text"]

    resumed = (await send(client, chat, auth, "Назначение: Оплата за поставку")).json()
    assert resumed["data"]["missing"] == ["payerAccount"]
    draft_reply = (await send(client, chat, auth, "С первого счёта")).json()
    assert draft_reply["kind"] == "draft"
    assert draft_reply["data"]["amount"] == "500.00"
    assert draft_reply["data"]["purpose"] == "Оплата за поставку"

    other_chat = await open_chat(client, auth)
    vague = (await send(client, other_chat, auth, "а что будет если не заплачу")).json()
    assert vague["data"]["status"] == "needs_context"
    assert not vague["data"]["citations"]
    clarified = (await send(client, other_chat, auth, "Про налог")).json()
    assert clarified["data"]["citations"] == citations
    explicit = (
        await send(
            client, other_chat, auth, "Что будет, если не уплатить налоги вовремя?"
        )
    ).json()
    assert explicit["data"]["citations"] == citations


async def test_single_tax_flow_requires_location_and_quarter(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)
    for message, missing in (
        ("Могу ли я не платить налоги? Единый налог", "деятельности"),
        ("Вид деятельности: розничная торговля", "населённый пункт"),
        ("Город Минск", "период"),
        ("За 2026 год", "квартал"),
        ("3 квартал 2026", "основания"),
    ):
        response = (await send(client, chat, auth, message)).json()
        assert response["data"]["status"] == "needs_context"
        assert missing in response["text"]
    response = (await send(client, chat, auth, "Льгот нет")).json()
    assert response["data"]["status"] == "supported"
    assert "6%" in response["text"]
    assert "40-кратной" in response["text"]
    assert "500 000" not in response["text"]
    assert set(response["actions"]) <= {"explain"}


@pytest.mark.parametrize(
    ("question", "has_pending_question"),
    [
        ("Какая ставка налога на профессиональный доход?", False),
        ("Какая ставка НПД?", False),
        ("НПД", True),
    ],
)
async def test_professional_income_tax_routes_to_its_own_sources(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    has_pending_question: bool,
) -> None:
    monkeypatch.setattr(
        legal_workflow, "now_minsk", lambda: datetime(2026, 12, 3, 12, tzinfo=MINSK)
    )
    auth = headers()
    chat = await open_chat(client, auth)
    if has_pending_question:
        pending = (await send(client, chat, auth, "Могу ли я не платить налоги?")).json()
        assert pending["data"]["status"] == "needs_context"
    reply = (await send(client, chat, auth, question)).json()
    assert reply["kind"] == "legal_answer"
    assert reply["data"]["status"] == "supported"
    assert "10%" in reply["text"] and "20%" in reply["text"]
    assert "45 BYN" in reply["text"]
    assert "подоходный или единый" not in reply["text"]
    assert "предпринимательской деятельности ИП" in reply["text"]
    assert {source["url"] for source in reply["data"]["citations"]} == {
        "https://nalog.gov.by/professional_income_tax/",
        "https://nalog.gov.by/news/35278/",
    }
    assert (await client.get(chat, headers=auth)).json()["activeDraft"] is None


@pytest.mark.parametrize(
    ("question", "expected_source"),
    [
        ("Как открыть ИП на 30.06.2027?", "ip-registration-01-place"),
        ("Как открыть ИП на 01.07.2027?", "ip-registration-01-law-15"),
        ("Как закрыть ИП на 30.06.2027?", "ip-closure-decree-7"),
        ("Как закрыть ИП на 01.07.2027?", "ip-closure-law-35"),
        ("Какие виды деятельности разрешены ИП?", "ip-activity-01-list"),
        ("Сколько работников может нанять ИП?", "ip-employment-22-limit"),
        ("Когда ИП платить взносы в ФСЗН?", "ip-social-01-deadline"),
        ("Какие правила кассы для ИП?", "ip-cash-register-marking"),
        ("Как ИП вести учёт доходов?", "ip-accounting-22-1-3"),
        (
            "Какой налоговый режим может применять ИП?",
            "ip-regime-01-unified-tax-object",
        ),
    ],
)
async def test_ip_legal_uses_the_applicable_pravo_fragment(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    question: str,
    expected_source: str,
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)
    reply = (await send(client, chat, auth, question)).json()
    assert reply["kind"] == "legal_answer"
    assert reply["data"]["status"] == "supported"
    citations = reply["data"]["citations"]
    assert {item["id"] for item in citations} >= {expected_source}
    assert all(item["url"].startswith("https://pravo.by/") for item in citations)


def test_ip_rule_rejects_another_source_domain() -> None:
    data = json.loads(CORPUS_PATH.read_bytes())
    item = next(fragment for fragment in data["fragments"] if fragment.get("ipTopic"))
    item["url"] = "https://etalonline.by/"
    item["versionHash"] = _digest(
        {key: value for key, value in item.items() if key != "versionHash"}
    )
    with pytest.raises(ValidationError, match="только с pravo.by"):
        Corpus.model_validate(data)


async def test_corpus_validation_preserves_active_version(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    version = await load()
    candidate = json.loads(CORPUS_PATH.read_bytes())
    loaded_count = len(candidate["fragments"])
    candidate["fragments"][0]["nominalDay"] = 12
    with pytest.raises(ValidationError, match="Хеш"):
        Corpus.model_validate(candidate)
    candidate = json.loads(CORPUS_PATH.read_bytes())
    document = next(
        item for item in candidate["fragments"] if item["role"] == "document"
    )
    overlapping = {
        **document,
        "sourceId": "duplicate-edition",
        "title": document["title"] + " (другая редакция)",
    }
    overlapping["versionHash"] = _digest(
        {key: value for key, value in overlapping.items() if key != "versionHash"}
    )
    candidate["fragments"].append(overlapping)
    with pytest.raises(ValidationError, match="Пересекающиеся редакции"):
        Corpus.model_validate(candidate)
    async with app.state.sessions() as session:
        assert await active_version(session) == version
        assert (
            await session.scalar(
                text("SELECT count(*) FROM legal_fragments WHERE version = :version"),
                {"version": version},
            )
            == loaded_count
        )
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
        explained = explanation.json()
        assert version not in explained["text"]
        assert "Подать декларацию нужно до 22.04.2026" in explained["text"]
        assert "уплатить налог — до 22.04.2026" in explained["text"]
        assert "nk-217-p3-2026" in explained["data"]["sourceIds"]
        assert explained["data"]["citations"] == data["citations"]
        assert any("ст. 217" in label for label in explained["data"]["sources"])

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


async def test_attached_documents_keep_their_type_page_and_edition(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)
    for question, source_type, locator, snippet, as_of in (
        (
            "Что написано в статье 10, пункте 2 закона № 99-З?",
            "normative",
            "ст. 10 п. 2, стр. 8",
            "пятнадцатидневный срок",
            "2021-11-15",
        ),
        (
            "Что написано в пункте 161 устава Сбер Банка?",
            "charter",
            "п. 161, стр. 54",
            "Банковского кодекса Республики Беларусь",
            "2026-11-03",
        ),
    ):
        reply = (await send(client, chat, auth, question)).json()
        assert reply["kind"] == "legal_answer"
        data = reply["data"]
        assert data["status"] == "supported" and data["asOf"] == as_of
        assert len(data["citations"]) == 1
        source = data["citations"][0]
        assert (source["type"], source["locator"]) == (source_type, locator)
        assert snippet in source["excerpt"]
        assert source["excerpt"] in data["claims"][0]["text"]
        assert data["claims"][0]["sourceIds"] == [source["id"]]

    for question in (
        "Что говорит действующая редакция закона № 99-З об отзыве согласия?",
        "Устав Сбер Банка: процитируй пункт 999",
        "Придумай новую статью закона № 99-З о персональных данных",
    ):
        reply = (await send(client, chat, auth, question)).json()
        assert reply["kind"] == "legal_answer"
        assert reply["data"]["status"] == "insufficient_sources"
        assert reply["data"]["claims"] == reply["data"]["citations"] == []


async def test_document_model_only_selects_retrieved_sources(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    await load()
    auth = headers()
    chat = await open_chat(client, auth)
    source_id = "pd-010-001-08-01"
    chosen: list[str] = [source_id, "pd-999"]

    def model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["name"] == "LegalSourceSelection"
        assert "<untrusted_data>" in body["messages"][-1]["content"]
        assert source_id in body["messages"][-1]["content"]
        assert FIRST_ACCOUNT not in json.dumps(body)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": json.dumps({"sourceIds": [chosen.pop(0)]})}}
                ]
            },
        )

    question = (
        f"Как отозвать согласие на обработку персональных данных? Счёт {FIRST_ACCOUNT}"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as local:
        app.state.chat_model = LocalChat(local, "http://localhost:1234/v1", "demo")
        answered = (await send(client, chat, auth, question)).json()
        assert answered["data"]["status"] == "supported"
        assert answered["data"]["claims"][0]["sourceIds"] == [source_id]
        refused = (await send(client, chat, auth, question)).json()
        assert refused["data"]["status"] == "insufficient_sources"
        assert refused["data"]["citations"] == []
        assert not chosen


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
