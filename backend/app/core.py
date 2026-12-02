from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_host: str = "localhost"
    db_port: int = 5432
    postgres_user: str = "bubi"
    postgres_db: str = "bubi"
    postgres_password: SecretStr = SecretStr("")
    bank_jwt_secret: SecretStr = SecretStr("")
    bank_base_url: str = "http://127.0.0.1:8000"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    bubi_chat_url: str = ""
    bubi_chat_model: str = "qwen3.8-27b-mlx"
    bubi_chat_api_key: SecretStr = SecretStr("")
    bubi_sms_mode: Literal["demo", "twilio"] = "demo"
    bubi_sms_account_sid: str = ""
    bubi_sms_auth_token: SecretStr = SecretStr("")
    bubi_sms_from: str = ""
    bubi_rag_enabled: bool = True
    bubi_demo_fault: Literal[
        "", "documents_500", "drop_create", "drop_sign", "reject_sign"
    ] = ""
    bubi_web_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value() or None,
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
