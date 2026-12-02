from uuid import UUID

from pydantic import JsonValue


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        data: dict[str, JsonValue] | None = None,
        trace_id: UUID | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.data = data or {}
        self.trace_id = trace_id
