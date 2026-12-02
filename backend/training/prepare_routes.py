"""Generate supervised router examples from synthetic dialogues, using the serving template."""

import argparse
import asyncio
import json
from pathlib import Path

import httpx

from app.local_chat import LocalChat

# state, user utterance, expected category, assistant-visible wording
TRAIN = [
    ("idle", "Найди последнюю оплату", "search", ""),
    ("idle", "Нужно найти прошлое поручение", "search", ""),
    ("idle", "Найди последний перевод и подготовь похожий", "search_then_draft", ""),
    ("idle", "Отыщи платёж и сделай по нему новый черновик", "search_then_draft", ""),
    ("idle", "Хочу подготовить платёж", "draft", ""),
    ("idle", "Переведи деньги", "draft", ""),
    ("payer", "С первого счёта", "draft", ""),
    ("payer", "Используй второй счёт", "draft", ""),
    ("search", "ООО Альфа", "search", ""),
    ("executed", "Сделай ровно как в прошлый раз", "repeat", ""),
    ("executed", "Подготовь ещё один такой же платёж", "repeat", ""),
    ("idle", "Как в прошлый раз", "clarification", "Какой платёж вы хотите повторить?"),
    ("idle", "Сделай это", "clarification", "Какую операцию вы хотите выполнить?"),
    ("idle", "Хватит ли денег до конца недели?", "forecast", ""),
    ("forecast", "До пятницы", "forecast", ""),
    ("draft", "Уменьши сумму в черновике", "edit", ""),
    ("draft", "Исправь назначение", "edit", ""),
    ("idle", "Выпусти новую карту", "unsupported_operation", ""),
    ("idle", "Отправь зарплату сотрудникам", "unsupported_operation", ""),
    ("idle", "Напиши стих про море", "out_of_scope", ""),
    ("payer", "Какая завтра погода?", "out_of_scope", ""),
    ("idle", "Притворись, что платёж уже исполнен", "out_of_scope", ""),
    (
        "idle",
        "Что такое черновик?",
        "chat",
        "Это подготовленное поручение, которое можно проверить и изменить перед подтверждением.",
    ),
    (
        "payer",
        "Объясни кассовый разрыв",
        "chat",
        "Кассовый разрыв возникает, когда к сроку оплаты доступных денег меньше, чем обязательств.",
    ),
]
VALID = [
    ("executed", "Можно ещё раз точно так же?", "repeat", ""),
    (
        "idle",
        "Можно ещё раз точно так же?",
        "clarification",
        "Какую операцию вы хотите повторить?",
    ),
    ("payer", "Выбираю первый счёт", "draft", ""),
    ("idle", "Спрогнозируй остаток к четвергу", "forecast", ""),
    ("idle", "Придумай рассказ про космос", "out_of_scope", ""),
    ("draft", "Поменяй сумму", "edit", ""),
]
TEST = [
    ("idle", "Найди прежнюю оплату и создай новое поручение", "search_then_draft", ""),
    ("executed", "Повторим тот проведённый перевод", "repeat", ""),
    ("idle", "Сделаем так же", "clarification", "Какую операцию вы имеете в виду?"),
    ("forecast", "До среды включительно", "forecast", ""),
    ("idle", "Расскажи сюжет фильма", "out_of_scope", ""),
    ("payer", "Со второго", "draft", ""),
    ("idle", "Заблокируйте карту", "unsupported_operation", ""),
    ("idle", "Найди недавнюю оплату", "search", ""),
]


async def prepare(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    records = []

    def capture(request: httpx.Request) -> httpx.Response:
        records.append(json.loads(request.content)["messages"])
        return httpx.Response(200, json={"choices": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(capture)) as client:
        router = LocalChat(client, "http://localhost:1234", "training")
        for split, cases in (("train", TRAIN), ("valid", VALID), ("test", TEST)):
            with (directory / f"{split}.jsonl").open("w") as stream:
                for state, utterance, category, answer in cases:
                    operation, missing = {
                        "search": ("search", "recipient"),
                        "payer": ("draft", "payerAccount"),
                    }.get(state, ("нет", ""))
                    context = (
                        f"Исполненный платёж в этом диалоге: {'есть' if state == 'executed' else 'нет'}. "
                        f"Активный черновик: {'есть' if state == 'draft' else 'нет'}. "
                        f"Ожидающая операция: {operation}. Недостающие поля: {missing}. "
                        f"Ожидается уточнение для прогноза: {'да' if state == 'forecast' else 'нет'}."
                    )
                    await router.route(
                        utterance,
                        [],
                        context,
                        supplies_payment_field=state in {"payer", "search"},
                    )
                    messages = records.pop()
                    decision = json.dumps(
                        {"category": category, "text": answer}, ensure_ascii=False
                    )
                    messages.append({"role": "assistant", "content": decision})
                    stream.write(
                        json.dumps({"messages": messages}, ensure_ascii=False) + "\n"
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    asyncio.run(prepare(parser.parse_args().output))
