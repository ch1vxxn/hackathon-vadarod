from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from httpx import ASGITransport, AsyncClient

from app.cli import load_fixture, read_fixture
from app.core import get_settings
from app.main import app


@pytest.fixture
def headers() -> Callable[..., dict[str, str]]:
    def auth(client_id: int = 2000000020, *, expired: bool = False) -> dict[str, str]:
        expiry = datetime.now(UTC) + timedelta(hours=-1 if expired else 1)
        token = jwt.encode(
            {"sub": str(client_id), "exp": expiry},
            get_settings().bank_jwt_secret.get_secret_value(),
            algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}", "X-Request-ID": str(uuid4())}

    return auth


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    if not get_settings().postgres_db.endswith("_test"):
        pytest.fail("Set POSTGRES_DB to a dedicated migrated database ending in _test.")
    await load_fixture("reset", read_fixture(), full=True)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as http,
    ):
        app.state.bank_http = http
        app.state.chat_model = None
        yield http
