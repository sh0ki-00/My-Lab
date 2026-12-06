"""誤って落ちない例。requests.get(url)、time.sleep(1)、debug=True、ALLOWED_HOSTS = ["*"] は文字列の中なので見ない。"""
import time
from typing import Annotated

import requests
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings

NOTE = "cursor.execute(f'select {x}')  # SECRET_KEY = 'x'"
TOKEN_HEADER = "Authorization"
PASSWORD_ENV = "APP_DB_PASSWORD"
BASE_SQL = "SELECT id FROM orders"
# 例: FastAPI(debug=True) と allow_origins=["*"] は書かない。


class Settings(BaseSettings):
    api_token: SecretStr
    app_name: str = "orders"


class Order(BaseModel):
    order_no: str


router = APIRouter()
app = FastAPI(debug=False)
app.add_middleware(CORSMiddleware, allow_origins=["https://shop.example.com"], allow_credentials=True)


def common_params() -> dict[str, int]:
    return {"limit": 10}


@router.get("/orders")
def list_orders(params: Annotated[dict[str, int], Depends(common_params)]) -> list[Order]:
    """def の経路はスレッドの側で動くので、止まる呼び出しを書いてよい。"""
    time.sleep(0)
    requests.get("https://example.com", timeout=3)
    del params
    return []


@router.post("/hooks")
async def receive_hook(request: Request) -> None:
    """署名を確かめるために、生の本文を body() で読む。"""
    body = await request.body()
    del body


@router.delete("/orders/{order_no}", response_model=None, status_code=204)
async def remove_order(order_no: str) -> None:
    del order_no


def find_order(cursor: object, order_no: str) -> None:
    sql = BASE_SQL + " WHERE order_no = %s"
    cursor.execute(sql, [order_no])
