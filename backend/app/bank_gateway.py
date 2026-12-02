from uuid import uuid4

import httpx
from pydantic import TypeAdapter, ValidationError

from app.schemas import BalanceView, ClientProfile, CounterpartyView, DocumentView


class BankReadError(Exception):
    def __init__(self, step: str, status: int | None = None) -> None:
        super().__init__(step)
        self.step = step
        self.status = status


class BankGateway:
    def __init__(
        self, http: httpx.AsyncClient, owner_id: int, authorization: str
    ) -> None:
        self.http = http
        self.client_path = f"/api/v1/clients/{owner_id}"
        self.authorization = authorization

    async def _read[T](
        self,
        path: str,
        shape: TypeAdapter[T],
        step: str,
        params: dict[str, str | int] | None = None,
    ) -> T:
        call = uuid4()
        try:
            response = await self.http.get(
                path,
                params=params,
                headers={
                    "Authorization": self.authorization,
                    "X-Request-ID": str(call),
                },
            )
            response.raise_for_status()
            value = shape.validate_json(response.content)
            emit(
                f"bank.{step}",
                "ok",
                call_id=call,
                httpStatus=response.status_code,
                resultCount=len(value) if isinstance(value, list) else 1,
            )
            return value
        except httpx.HTTPStatusError as exc:
            emit(
                f"bank.{step}",
                "error",
                call_id=call,
                httpStatus=exc.response.status_code,
            )
            raise BankReadError(step, exc.response.status_code) from exc
        except (httpx.RequestError, ValidationError) as exc:
            emit(
                f"bank.{step}", "error", call_id=call, code="BANK_RESPONSE_UNAVAILABLE"
            )
            raise BankReadError(step) from exc

    async def profile(self) -> ClientProfile:
        return await self._read(
            self.client_path, TypeAdapter(ClientProfile), "accounts"
        )

    async def counterparties(self) -> list[CounterpartyView]:
        return await self._read(
            f"{self.client_path}/counterparties",
            TypeAdapter(list[CounterpartyView]),
            "counterparties",
        )

    async def history(self) -> list[DocumentView]:
        docs: list[DocumentView] = []
        limit = 100
        shape: TypeAdapter[list[DocumentView]] = TypeAdapter(list[DocumentView])
        while True:
            page = await self._read(
                f"{self.client_path}/documents",
                shape,
                "documents",
                {
                    "docType": "PAYDOCBY",
                    "statusId": 17041,
                    "limit": limit,
                    "offset": len(docs),
                },
            )
            docs.extend(page)
            if len(page) < limit:
                return docs

    async def balance(self, iban: str) -> BalanceView:
        return await self._read(
            f"/api/v1/accounts/{iban}/balance", TypeAdapter(BalanceView), "balance"
        )


from app.audit import emit
