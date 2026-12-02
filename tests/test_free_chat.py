import json
from collections.abc import Callable
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import httpx
import pytest
from google.genai import types
from google.genai.client import AsyncClient as GeminiClient

from app.gemini_chat import GeminiChat
from app.local_chat import LocalChat
from app.main import app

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
        "Покажи прогноз погоды",
        "Закажи чековую книжку",
    ]


async def test_local_chat_endpoint_rejects_cloud_config() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(ValueError, match="локальный"):
            LocalChat(client, "https://ollama.com", "qwen2.5:1.5b")
        with pytest.raises(ValueError, match="локальной"):
            LocalChat(client, "http://localhost:1234/v1", "model:cloud")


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
