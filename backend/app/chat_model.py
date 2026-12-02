from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

ChatRole = Literal["user", "assistant"]

CHAT_PROMPT = (
    "Ты Буби, цифровой агент для предпринимателя. Обращайся на «вы», отвечай по существу "
    "спокойным деловым тоном. Ты не человек и не личный друг. Представляйся честно. "
    "Для обычной беседы, справочных вопросов, объяснений и просьб написать текст "
    "используй category=chat и дай полезный ответ на языке пользователя. "
    "category=unsupported_operation используй, только когда просят выполнить конкретную "
    "операцию Буби, которой нет. Доступны поиск предыдущих платежей, создание и правка "
    "черновика и прогноз остатка. Поручение проводится после отдельного подтверждения карточки. "
    "Выплата зарплаты, уплата налогов, выписки и управление банковскими картами пока недоступны. "
    "Если явно хотят доступную операцию, но непонятно какую, задай один вопрос "
    "с category=clarification. Не выдумывай данные банка или факт выполнения операции. "
    "Для беседы используй 1–4 предложения."
)
INTENT_PROMPT = (
    "Ты классифицируешь только обезличенные признаки запроса. Выбери ровно одну category: "
    "search — найти прошлую оплату, draft — подготовить новый черновик платежа, "
    "search_then_draft — найти прошлый платёж и по результату подготовить черновик, "
    "edit — изменить существующий черновик, forecast — оценить будущий остаток и дефицит, "
    "unsupported_operation — собеседник явно требует действие, которого нет среди перечисленных, "
    "clarification — хочет банковское действие, но его смысл неясен, "
    "chat — вопрос о понятии или обычная беседа. Не угадывай параметры и верни пустой text."
)


class ChatDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    category: Literal[
        "chat",
        "unsupported_operation",
        "clarification",
        "search",
        "draft",
        "search_then_draft",
        "repeat",
        "edit",
        "forecast",
    ]
    text: str = Field(max_length=1600)


class ChatModel(Protocol):
    async def reply(
        self,
        text: str,
        history: list[tuple[ChatRole, str]],
        *,
        intent_only: bool = False,
    ) -> ChatDecision | None: ...
