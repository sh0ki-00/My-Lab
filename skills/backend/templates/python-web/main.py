"""FastAPI の小さなアプリの雛形。入力と応答は Pydantic のモデル、設定は Settings から読む。

経路を足すときは、引数をモデルで受け、返り値の型を書く。DB や外の API を await で呼べないなら def で書く。
"""
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from settings import Settings, get_settings

ALLOWED_METHODS = ["GET", "POST"]
ALLOWED_HEADERS = ["Authorization", "Content-Type", "Idempotency-Key"]

router = APIRouter(prefix="/v1")
SettingsDep = Annotated[Settings, Depends(get_settings)]


class HealthOut(BaseModel):
    """生きているかの応答。欄はこの 2 つだけを返す。"""

    status: str
    app_name: str


@router.get("/health")
async def read_health(settings: SettingsDep) -> HealthOut:
    return HealthOut(status="ok", app_name=settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, openapi_url=settings.openapi_url)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
    )
    app.include_router(router)
    return app
