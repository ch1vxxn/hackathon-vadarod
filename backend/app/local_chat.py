from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from app.chat_model import CHAT_PROMPT, INTENT_PROMPT, ChatDecision, ChatRole
from app.chat_privacy import bank_intent_hint


def validate_local_chat(url: str, model: str) -> None:
    endpoint = urlsplit(url)
    host = endpoint.hostname
    if (
        endpoint.scheme not in {"http", "https"}
        or not host
        or (
            endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        )
    ):
        raise ValueError("BUBI_CHAT_URL должен указывать на локальный HTTP API модели.")
    if host not in {"localhost", "ollama", "host.docker.internal"}:
        try:
            address = ip_address(host)
        except ValueError:
            raise ValueError(
                "Для BUBI_CHAT_URL укажите локальный адрес модели."
            ) from None
        if not (address.is_loopback or address.is_private or address.is_link_local):
            raise ValueError("Для BUBI_CHAT_URL укажите локальный адрес модели.")
    if not model or model.casefold().endswith(("-cloud", ":cloud")):
        raise ValueError("BUBI_CHAT_MODEL должен содержать имя локальной модели.")


class LocalChat:
    def __init__(self, client: httpx.AsyncClient, url: str, model: str) -> None:
        validate_local_chat(url, model)
        self._client = client
        self._endpoint = f"{url.rstrip('/')}/api/chat"
        self._model = model

    async def reply(
        self,
        text: str,
        history: list[tuple[ChatRole, str]],
        *,
        intent_only: bool = False,
    ) -> ChatDecision | None:
        if intent_only:
            text, history = bank_intent_hint(text), []
            if not text:
                return None
        messages = [
            {"role": role, "content": content}
            for role, content in [
                ("system", INTENT_PROMPT if intent_only else CHAT_PROMPT),
                *history,
                ("user", text[:4000]),
            ]
        ]
        try:
            response = await self._client.post(
                self._endpoint,
                json={
                    "model": self._model,
                    "messages": messages,
                    "stream": False,
                    "format": ChatDecision.model_json_schema(),
                    "options": {"temperature": 0, "num_predict": 200},
                },
            )
            response.raise_for_status()
            return ChatDecision.model_validate_json(
                response.json()["message"]["content"]
            )
        except (httpx.HTTPError, ValidationError, ValueError, KeyError, TypeError):
            return None
