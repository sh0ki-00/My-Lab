"""設定の読み方の雛形。値は環境変数から読み、秘密は SecretStr で持つ。

環境変数の名前は、欄の名前に APP_ を付けた物になる（例: APP_DATABASE_URL）。
既定値の無い欄は、環境変数が無ければ起動の時に止まる。秘密の欄には既定値を置かない。
"""
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """API の設定。欄を足すときは、型と、既定値を置いてよいかを決める。"""

    model_config = SettingsConfigDict(env_prefix="APP_")

    app_name: str = "sample-api"
    database_url: SecretStr
    cors_origins: list[str]
    openapi_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    """設定を 1 回だけ読む。試験では app.dependency_overrides で差し替える。"""
    return Settings()
