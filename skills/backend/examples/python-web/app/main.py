"""注文の API の入口。設定は Settings から読み、CORS は許す origin を設定から並べる。"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.orders import router
from app.settings import get_settings

ALLOWED_METHODS = ["GET", "POST"]
ALLOWED_HEADERS = ["Authorization", "Content-Type", "Idempotency-Key"]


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
