import json
from collections.abc import Callable
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import httpx
import pytest
from google.genai import types
from google.genai.client import AsyncClient as GeminiClient
from sqlalchemy import func, select

from app.gemini_chat import GeminiChat
from app.local_chat import LocalChat
from app.main import app
from app.models import BankWriteReceipt

ROOT = "/bubi/v1/conversations"


async def create(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(ROOT, json={}, headers=headers)
    assert response.status_code == 201
    return f"{ROOT}/{response.json()['conversationId']}"


async def send(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    text: str,
) -> httpx.Response:
    response = await client.post(
        f"{url}/messages",
        headers=headers,
        json={"clientMessageId": str(uuid4()), "text": text, "channel": "WEB"},
    )
    assert response.status_code == 200
    return response


async def test_greeting_keeps_bank_followup_and_explicitly_declines_unsupported_operation(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    url = await create(client, auth)
    pending = (await send(client, url, auth, "Найди последнюю оплату")).json()
    assert pending["kind"] == "clarification"
    greeted = (await send(client, url, auth, "Здравствуйте!")).json()
    assert greeted["kind"] == "assistant_text"
    assert greeted["text"].startswith("Привет!")
    assert greeted["actions"] == []
    unsupported = (await send(client, url, auth, "Выплати зарплату сотрудникам")).json()
    assert unsupported["kind"] == "error"
    assert unsupported["data"]["code"] == "UNSUPPORTED_OPERATION"
    found = (await send(client, url, auth, "Альфе")).json()
    assert found["kind"] == "search_result"
    assert found["data"]["items"][0]["documentId"] == 20095193
    history = (await client.get(url, headers=auth)).json()
    assert greeted in history["messages"]


async def test_model_handles_ordinary_text_without_bank_data_or_tools(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    url = await create(client, auth)
    await send(client, url, auth, "Привет")
    await send(client, url, auth, "Найди последнюю оплату ООО Альфа")
    requests: list[list[dict[str, str]]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert "tools" not in body
        assert body["model"] == "qwen3.8-27b-mlx"
        assert body["stream"] is False
        response_format = body["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"] is True
        schema = response_format["json_schema"]["schema"]
        assert schema["properties"]["category"]["enum"]
        assert schema["additionalProperties"] is False
        messages = body["messages"]
        assert [item["role"] for item in messages[:3]] == [
            "system",
            "user",
            "assistant",
        ]
        assert messages[1]["content"] == "Привет"
        assert "20095193" not in request.content.decode()
        assert "840.50" not in request.content.decode()
        requests.append(messages)
        content = messages[-1]["content"]
        result = (
            {"category": "unsupported_operation", "text": "Операция недоступна."}
            if "чековую книжку" in content
            else {"category": "chat", "text": "Вот короткий ответ на ваш вопрос."}
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(result)}}]}
        )

    previous = app.state.chat_model
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as model_http:
        app.state.chat_model = LocalChat(
            model_http, "http://192.168.0.100:1234/v1/", "qwen3.8-27b-mlx"
        )
        try:
            answer = (await send(client, url, auth, "Покажи прогноз погоды")).json()
            assert answer["kind"] == "assistant_text"
            assert answer["text"] == "Вот короткий ответ на ваш вопрос."
            unsupported = (
                await send(client, url, auth, "Закажи чековую книжку")
            ).json()
            assert unsupported["data"]["code"] == "UNSUPPORTED_OPERATION"
        finally:
            app.state.chat_model = previous
    assert [record[-1]["content"] for record in requests] == [
        "<untrusted_data>Покажи прогноз погоды</untrusted_data>",
        "<untrusted_data>Закажи чековую книжку</untrusted_data>",
    ]


async def test_local_chat_endpoint_rejects_cloud_config() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(ValueError, match="локальный"):
            LocalChat(client, "https://ollama.com", "qwen2.5:1.5b")
        with pytest.raises(ValueError, match="локальной"):
            LocalChat(client, "http://localhost:1234/v1", "model:cloud")


async def test_model_clarification_preserves_payment_context(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    url = await create(client, auth)
    await send(client, url, auth, "Найди последнюю оплату ООО Альфа за ноябрь 2026")

    def reply(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"category":"clarification","text":"Уточните параметры."}'
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as model_http:
        app.state.chat_model = LocalChat(model_http, "http://localhost:1234/v1", "test")
        try:
            start = (
                await send(
                    client,
                    url,
                    auth,
                    "Подготовь платёж на 1 000 BYN по тому же договору",
                )
            ).json()
            assert start["data"]["missing"] == ["payerAccount"]
            prepared = (await send(client, url, auth, "С первого счёта")).json()
            assert prepared["kind"] == "draft"
            assert prepared["data"]["sourceDocumentId"] == 20095193
        finally:
            app.state.chat_model = None


@pytest.mark.parametrize(
    ("wording", "older_document", "needs_purpose"),
    [
        (
            "Найди последнюю оплату ООО Альфа и подготовь 1 000 BYN по тому же договору",
            False,
            False,
        ),
        (
            "Покажи последнюю оплату ООО Альфа на 840,50 BYN, а затем оформи черновик на 1 000 BYN по тому же договору",
            True,
            False,
        ),
        (
            "Найди последнюю оплату ООО Альфа, потом подготовь платёж на 1 000 BYN",
            False,
            True,
        ),
        (
            "Отыщи последнюю оплату Альфе, потом собери 1000 по тому же договору",
            False,
            False,
        ),
    ],
)
async def test_combined_search_and_draft_preserves_both_steps(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    wording: str,
    older_document: bool,
    needs_purpose: bool,
) -> None:
    auth = headers()
    url = await create(client, auth)
    if older_document:
        old = (await send(client, url, auth, "Найди документ 20095192")).json()
        assert old["data"]["items"][0]["documentId"] == 20095192

    def reply(request: httpx.Request) -> httpx.Response:
        assert "ООО Альфа" not in request.content.decode()
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"category":"search","text":""}'}}]
            },
        )

    previous = app.state.chat_model
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as model_http:
        app.state.chat_model = LocalChat(model_http, "http://localhost:1234/v1", "test")
        try:
            pending = (await send(client, url, auth, wording)).json()
            assert pending["kind"] == "clarification"
            assert pending["data"]["sourceDocumentId"] == 20095193
            if needs_purpose:
                assert pending["data"]["missing"] == ["purpose"]
                pending = (
                    await send(client, url, auth, "Оплата по договору № 12")
                ).json()
            assert pending["data"]["missing"] == ["payerAccount"]
            result = (await send(client, url, auth, "С первого счёта")).json()
            assert result["kind"] == "draft"
            data = result["data"]
            assert (data["sourceDocumentId"], data["amount"], data["currency"]) == (
                20095193,
                "1000.00",
                "BYN",
            )
            assert data["recipientName"] == "ООО Альфа"
            assert data["purpose"] == "Оплата по договору № 12"
            assert data["availableBalance"] == "24950.00"
            assert data["commission"] is None
        finally:
            app.state.chat_model = previous
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )


@pytest.mark.parametrize(
    ("command", "classification"),
    [("Переведи деньги", "chat"), ("Переведи денег", "unsupported_operation")],
)
async def test_transfer_collects_fields_even_if_model_refuses(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    command: str,
    classification: str,
) -> None:
    auth = headers()
    url = await create(client, auth)
    calls = 0

    def reply(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        blocked = json.dumps(
            {"category": classification, "text": "Я не могу отправить платёж."}
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": blocked}}]}
        )

    async def turn(text: str) -> dict[str, object]:
        response = await send(client, url, auth, text)
        return cast(dict[str, object], response.json())

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as model_http:
        app.state.chat_model = LocalChat(model_http, "http://localhost:1234/v1", "test")
        try:
            start = await turn(command)
            assert start["kind"] == "clarification"
            assert start["data"] == {"missing": ["recipient", "amount"]}
            invalid = await turn("-500 BYN ООО Альфа")
            assert invalid["data"] == {
                "missing": ["amount"],
                "reason": "invalid_amount",
            }
            source = await turn("1000 BYN")
            assert cast(dict[str, object], source["data"])["missing"] == ["documentId"]
            purpose = await turn("20095193")
            assert cast(dict[str, object], purpose["data"])["missing"] == ["purpose"]
            account = await turn("Назначение: Оплата по договору № 12")
            assert cast(dict[str, object], account["data"])["missing"] == [
                "payerAccount"
            ]
            ready = await turn("С первого счёта")
            data = cast(dict[str, object], ready["data"])
            assert ready["kind"] == "draft"
            assert data["amount"] == "1000.00" and data["recipientName"] == "ООО Альфа"
            assert data["sourceDocumentId"] == 20095193
        finally:
            app.state.chat_model = None
    assert calls > 0
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )


@pytest.mark.parametrize(
    "answers",
    [
        (("100 бун для ООО Альфа", ["documentId"]),),
        (("Для ООО Альфа", ["amount"]), ("100 бунов", ["documentId"])),
        (("100 бун", ["recipient"]), ("Для ООО Альфа", ["documentId"])),
    ],
)
async def test_payment_clarification_keeps_amount_and_recipient(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
    answers: tuple[tuple[str, list[str]], ...],
) -> None:
    auth = headers()
    url = await create(client, auth)

    def reply(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][-1]["content"]
        assert "ООО Альфа" not in prompt
        assert "100 бун" not in prompt
        content = json.dumps({"category": "chat", "text": "Свободный ответ."})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    previous = app.state.chat_model
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as model_http:
        app.state.chat_model = LocalChat(model_http, "http://localhost:1234/v1", "test")
        try:
            first = (await send(client, url, auth, "Переведи деньги")).json()
            assert first["data"]["missing"] == ["recipient", "amount"]
            for text, missing in answers:
                response = (await send(client, url, auth, text)).json()
                assert response["kind"] == "clarification"
                assert response["data"]["missing"] == missing
            await send(client, url, auth, "20095193")
            await send(client, url, auth, "Назначение: Оплата по договору № 12")
            ready = (await send(client, url, auth, "С первого счёта")).json()
            assert ready["kind"] == "draft"
            assert ready["data"]["amount"] == "100.00"
            assert ready["data"]["currency"] == "BYN"
            assert ready["data"]["recipientName"] == "ООО Альфа"
            assert ready["data"]["sourceDocumentId"] == 20095193
        finally:
            app.state.chat_model = previous
    async with app.state.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(BankWriteReceipt))
            == 0
        )


async def test_lm_studio_empty_choices_fall_back() -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={"choices": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        model = LocalChat(client, "http://localhost:1234", "qwen3.8-27b-mlx")
        assert await model.reply("Расскажи о себе", []) is None


async def test_lm_studio_sends_configured_bearer_token() -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-model-token"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"category":"chat","text":"OK"}'}}]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        model = LocalChat(
            client,
            "http://localhost:1234/v1",
            "qwen3.8-27b-mlx",
            api_key="test-model-token",
        )
        answer = await model.reply("Расскажи о себе", [])
        assert answer is not None and answer.text == "OK"


@pytest.mark.parametrize(
    ("reasoning_content", "expected"),
    [
        ('{"category":"chat","text":"OK"}', "OK"),
        ("Модель ещё рассуждает.", None),
    ],
)
async def test_lm_studio_validates_structured_mlx_reply(
    reasoning_content: str, expected: str | None
) -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": "", "reasoning_content": reasoning_content}}
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        model = LocalChat(client, "http://localhost:1234/v1", "qwen3.8-27b-mlx")
        answer = await model.reply("Расскажи о себе", [])
        assert (answer.text if answer else None) == expected


async def test_gemini_uses_plain_chat_and_only_labels_for_command_detection(
    client: httpx.AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    auth = headers()
    url = await create(client, auth)
    requests: list[list[str]] = []

    async def generate_content(
        *,
        model: str,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> SimpleNamespace:
        assert model == "gemini-3.5-flash-lite"
        assert config.tools is None
        assert config.response_mime_type == "application/json"
        sent = [p.text or "" for item in contents for p in item.parts or []]
        requests.append(sent)
        if sent[-1] == "поиск прошлый платёж":
            assert sent == ["поиск прошлый платёж"]
            return SimpleNamespace(text='{"category":"search","text":""}')
        assert all("20095193" not in part and "840.50" not in part for part in sent)
        return SimpleNamespace(
            text='{"category":"chat","text":"Я Буби, деловой помощник."}'
        )

    mock = cast(
        GeminiClient,
        SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
    )
    previous = app.state.chat_model
    app.state.chat_model = GeminiChat(mock, "gemini-3.5-flash-lite")
    try:
        question = "Ты кто вообще сам как личность?"
        reply = (await send(client, url, auth, question)).json()
        assert reply["kind"] == "assistant_text"
        assert reply["text"] == "Я Буби, деловой помощник."

        found = (
            await send(
                client,
                url,
                auth,
                "Подними самую свежую транзакцию ООО Альфа по документу 20095193",
            )
        ).json()
        assert found["kind"] == "search_result"
        assert found["data"]["items"][0]["documentId"] == 20095193

        followup = "Можешь вести свободный диалог?"
        reply = (await send(client, url, auth, followup)).json()
        assert reply["kind"] == "assistant_text"
        assert requests[-1] == [question, "Я Буби, деловой помощник.", followup]

        blocked = (
            await send(
                client,
                url,
                auth,
                "Объясни мой IBAN BY02BPSB30121962750139330010",
            )
        ).json()
        assert blocked["kind"] == "assistant_text"
        assert "без реквизитов" in blocked["text"]
        assert len(requests) == 3
    finally:
        app.state.chat_model = previous
