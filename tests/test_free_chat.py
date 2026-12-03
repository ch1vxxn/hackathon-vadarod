import asyncio
import json
from collections.abc import Callable
from typing import cast
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from starlette.types import Message as ASGIMessage
from starlette.types import Receive, Scope, Send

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


async def test_web_disconnect_cancels_model_and_rolls_back_turn(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    url = await create(client, auth)
    model_started = asyncio.Event()
    disconnect = asyncio.Event()
    model_cancelled = asyncio.Event()

    async def blocked_model(request: httpx.Request) -> httpx.Response:
        model_started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            model_cancelled.set()
            raise
        raise AssertionError("The model request should be cancelled")

    async def disconnecting_app(scope: Scope, receive: Receive, send: Send) -> None:
        body_received = False

        async def receive_with_disconnect() -> ASGIMessage:
            nonlocal body_received
            if body_received:
                await disconnect.wait()
                return {"type": "http.disconnect"}
            message = await receive()
            body_received = not message.get("more_body", False)
            return message

        await app(scope, receive_with_disconnect, send)

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(blocked_model)) as model_http,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(disconnecting_app), base_url="http://test"
        ) as browser,
    ):
        app.state.chat_model = LocalChat(model_http, "http://localhost:1234/v1", "test")
        body = {
            "clientMessageId": str(uuid4()),
            "text": "Объясни, что такое кассовый разрыв",
            "channel": "WEB",
        }
        try:
            async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
                pending = tasks.create_task(
                    browser.post(
                        f"{url}/messages",
                        json=body,
                        headers={
                            **auth,
                            "Accept": "text/event-stream, application/json;q=0.9",
                        },
                    )
                )
                await model_started.wait()
                disconnect.set()
                await model_cancelled.wait()
            assert pending.result().status_code == 499
        finally:
            app.state.chat_model = None

    history = await client.get(url, headers=auth)
    assert history.json()["messages"] == []
    # The same clientMessageId can be retried after rollback.
    retried = await client.post(f"{url}/messages", json=body, headers=auth)
    assert retried.status_code == 200
    assert len((await client.get(url, headers=auth)).json()["messages"]) == 2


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
    unsupported = (await send(client, url, auth, "Заблокируй карту")).json()
    assert unsupported["kind"] == "error"
    assert unsupported["data"]["code"] == "UNSUPPORTED_OPERATION"
    found = (await send(client, url, auth, "Альфе")).json()
    assert found["kind"] == "search_result"
    assert found["data"]["items"][0]["documentId"] == 20095193
    history = (await client.get(url, headers=auth)).json()
    assert greeted in history["messages"]


async def test_official_certificates_are_explicitly_unsupported(
    client: httpx.AsyncClient, headers: Callable[..., dict[str, str]]
) -> None:
    auth = headers()
    chat = await create(client, auth)
    for question in (
        "Какие справки для предпринимателей ты можешь помочь получить?",
        "Закажи справку об отсутствии задолженности",
    ):
        response = (await send(client, chat, auth, question)).json()
        assert response["data"]["code"] == "UNSUPPORTED_OPERATION"
        assert "официальные справки" in response["text"].lower()
        assert set(response["actions"]) <= {"explain"}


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
            answer = (
                await send(client, url, auth, "Объясни, что такое кассовый разрыв")
            ).json()
            assert answer["kind"] == "assistant_text"
            assert answer["text"] == "Вот короткий ответ на ваш вопрос."
            off_topic = (
                await send(client, url, auth, "Расскажи анекдот про кота")
            ).json()
            assert off_topic["text"] == (
                "Я помогаю с платежами, прогнозом остатка и вопросами о законодательстве для ИП."
            )
            unsupported = (
                await send(client, url, auth, "Закажи чековую книжку")
            ).json()
            assert unsupported["data"]["code"] == "UNSUPPORTED_OPERATION"
        finally:
            app.state.chat_model = previous
    assert [record[-1]["content"] for record in requests] == [
        "<untrusted_data>Объясни, что такое кассовый разрыв</untrusted_data>",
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


def test_elliptical_followups_use_the_requested_field() -> None:
    from datetime import date

    from app.forecast_input import ForecastContext, parse_forecast
    from app.payment_input import parse_payment

    assert parse_payment("Со второго", missing=["payerAccount"]).account_position == 1
    assert parse_payment("Со второго").account_position is None
    forecast = parse_forecast(
        "До среды включительно", date(2026, 12, 3), ForecastContext(waiting=True)
    )
    assert forecast.until == date(2026, 12, 9)
