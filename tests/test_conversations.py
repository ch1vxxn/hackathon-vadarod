import asyncio
from collections.abc import Callable
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient

from app.cli import load_fixture, read_fixture
from app.core import get_settings
from app.main import app

CONVERSATIONS = "/bubi/v1/conversations"


async def conversation_path(client: AsyncClient, auth: dict[str, str]) -> str:
    created = await client.post(CONVERSATIONS, json={}, headers=auth)
    assert created.status_code == 201
    return f"{CONVERSATIONS}/{UUID(created.json()['conversationId'])}"


async def test_web_and_ios_restore_the_same_history(
    client: AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    url = await conversation_path(client, headers())
    initial = (await client.get(url, headers=headers())).json()
    assert initial["messages"] == []
    assert initial["activeDraft"] is None

    body = {
        "clientMessageId": str(uuid4()),
        "text": "Найди последнюю оплату",
        "channel": "WEB",
    }
    first = await client.post(f"{url}/messages", json=body, headers=headers())
    assert first.status_code == 200
    assert first.json()["kind"] == "clarification"

    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://test"
    ) as iphone:
        initial_ios = (await iphone.get(url, headers=headers())).json()
        user, reply = initial_ios["messages"]
        assert reply == first.json()
        assert user["text"] == body["text"]
        assert user["kind"] == "user_text"
        assert user["role"] == "user"
        assert user["data"] == {}
        assert user["actions"] == []
        assert UUID(user["traceId"]) == UUID(reply["traceId"])
        second = await iphone.post(
            f"{url}/messages",
            json={
                **body,
                "clientMessageId": str(uuid4()),
                "text": "Уточнение с iPhone",
                "channel": "IOS",
                "inputMode": "voice",
            },
            headers=headers(),
        )
        assert second.status_code == 200

    await load_fixture("reset", read_fixture())
    web = (await client.get(url, headers=headers())).json()
    assert web["messages"][:2] == [user, reply]
    assert web["messages"][2]["text"] == "Уточнение с iPhone"
    assert web["messages"][3] == second.json()
    assert web["activeDraft"] is None


async def test_concurrent_message_retry_only_writes_one_turn(
    client: AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    url = await conversation_path(client, headers())
    endpoint = f"{url}/messages"
    body = {"clientMessageId": str(uuid4()), "text": "Проверка", "channel": "WEB"}
    first, retry = await asyncio.gather(
        client.post(endpoint, json=body, headers=headers()),
        client.post(endpoint, json=body, headers=headers()),
    )
    assert first.status_code == retry.status_code == 200
    assert first.json() == retry.json()
    assert len((await client.get(url, headers=headers())).json()["messages"]) == 2
    for changed in (
        {"text": "другой текст"},
        {"channel": "IOS"},
        {"inputMode": "voice"},
    ):
        conflict = await client.post(
            endpoint, json={**body, **changed}, headers=headers()
        )
        assert conflict.status_code == 409
        assert conflict.json()["kind"] == "error"
        assert conflict.json()["data"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_ownership_auth_and_validation(
    client: AsyncClient,
    headers: Callable[..., dict[str, str]],
) -> None:
    url = await conversation_path(client, headers())
    endpoint = f"{url}/messages"
    other = headers(2000000022)
    body = {"clientMessageId": str(uuid4()), "text": "вопрос", "channel": "WEB"}
    for response in (
        await client.get(url, headers=other),
        await client.post(endpoint, json=body, headers=other),
        await client.get(f"{CONVERSATIONS}/{uuid4()}", headers=headers()),
    ):
        assert response.status_code == 404
        assert response.json()["data"]["code"] == "CONVERSATION_NOT_FOUND"

    unauthorized = await client.get(url, headers=headers(expired=True))
    assert unauthorized.status_code == 401
    assert unauthorized.json()["data"]["code"] == "UNAUTHORIZED"
    invalid = await client.post(endpoint, json={**body, "text": " "}, headers=headers())
    assert invalid.status_code == 422
    assert invalid.json()["data"]["code"] == "INVALID_FIELD"
    malformed = await client.post(
        endpoint, content="{", headers={**headers(), "Content-Type": "application/json"}
    )
    assert malformed.status_code == 400
    assert malformed.json()["data"]["code"] == "INVALID_JSON"


async def test_web_origin_can_send_authorized_requests(client: AsyncClient) -> None:
    origins = {
        value.strip()
        for value in get_settings().bubi_web_origins.split(",")
        if value.strip()
    }
    origin = next(iter(origins), "http://localhost:5173")
    preflight = await client.options(
        CONVERSATIONS,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    if origins:
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin
    else:
        assert preflight.status_code == 400
