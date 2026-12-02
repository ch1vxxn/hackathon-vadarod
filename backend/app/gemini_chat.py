from asyncio import timeout

import httpx
from google.genai import errors, types
from google.genai.client import AsyncClient
from pydantic import ValidationError

from app.chat_model import CHAT_PROMPT, INTENT_PROMPT, ChatDecision, ChatRole
from app.chat_privacy import bank_intent_hint, public_chat_text


class GeminiChat:
    def __init__(self, client: AsyncClient, model: str) -> None:
        self._client = client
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
        elif not public_chat_text(text):
            return None

        contents = [
            types.Content(
                role="model" if role == "assistant" else "user",
                parts=[types.Part.from_text(text=content)],
            )
            for role, content in history
            if public_chat_text(content)
        ]
        contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=text)])
        )
        try:
            async with timeout(14):
                response = await self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=INTENT_PROMPT
                        if intent_only
                        else CHAT_PROMPT,
                        response_mime_type="application/json",
                        response_schema=ChatDecision,
                        max_output_tokens=400,
                        thinking_config=(
                            types.ThinkingConfig(
                                thinking_level=types.ThinkingLevel.MINIMAL
                            )
                            if self._model.startswith("gemini-3")
                            else None
                        ),
                    ),
                )
            return ChatDecision.model_validate_json(response.text or "")
        except (TimeoutError, errors.APIError, httpx.HTTPError, ValidationError):
            return None
