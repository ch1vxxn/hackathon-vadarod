import asyncio
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.core import get_settings
from app.payment_input import CurrencyCode


class DemoExtraction(BaseModel):
    intent: Literal["search", "draft", "edit", "unknown"]
    amount: str | None
    currency: CurrencyCode | None
    recipient: str | None
    period: str | None


async def check_gemini(api_key: str, model: str) -> DemoExtraction:
    from google import genai
    from google.genai import types

    prompt = (
        "Извлеки поля из вымышленного примера. Для отсутствующего поля верни null. "
        "Сумму верни строкой с десятичной точкой. "
        "Пример: Подготовь платёж вымышленному получателю «Орбита» на 125.30 BYN."
    )
    async with genai.Client(api_key=api_key).aio as client:
        response = await client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=DemoExtraction,
            ),
        )
        return DemoExtraction.model_validate_json(response.text or "")


def main() -> None:
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        raise SystemExit("Укажите GEMINI_API_KEY в backend/.env.")
    try:
        result = asyncio.run(check_gemini(key, settings.gemini_model))
    except ImportError:
        raise SystemExit("Установите requirements-gemini.txt.") from None
    except ValidationError:
        raise SystemExit(
            "Gemini вернул ответ, который не прошёл проверку схемы."
        ) from None
    print(result.model_dump_json())


if __name__ == "__main__":
    main()
