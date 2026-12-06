"""注文の API の設定。値は環境変数から読み、秘密は SecretStr で持つ。

環境変数の名前は、欄の名前に ORDERS_ を付けた物（例: ORDERS_RATE_API_KEY）。
秘密の欄には既定値を置かないので、環境変数が無ければ起動の時に止まる。
"""
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RATE_TIMEOUT_S = 3.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ORDERS_")

    app_name: str = "orders-api"
    database_url: SecretStr
    rate_api_url: str
    rate_api_key: SecretStr
    rate_timeout_s: float = RATE_TIMEOUT_S
    cors_origins: list[str]
    openapi_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    """設定を 1 回だけ読む。試験では app.dependency_overrides で差し替える。"""
    return Settings()
