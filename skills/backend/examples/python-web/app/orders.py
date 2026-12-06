"""注文の経路。入力は Pydantic のモデルで受け、返り値の型で応答の欄を絞る。"""
from http import HTTPStatus
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends

from app.schemas import OrderCreate, OrderOut, RateOut
from app.settings import Settings, get_settings

UNIT_PRICE_YEN = 100
DRAFT_ORDER_NO = "A-0001"

router = APIRouter(prefix="/v1")
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("/orders", status_code=HTTPStatus.CREATED)
def create_order(body: OrderCreate) -> OrderOut:
    """DB を同期の部品で書く想定なので def にする。FastAPI がスレッドの側で動かす。"""
    total_yen = sum(line.qty for line in body.lines) * UNIT_PRICE_YEN
    return OrderOut(order_no=DRAFT_ORDER_NO, total_yen=total_yen)


@router.get("/rates/{currency}")
async def read_rate(currency: str, settings: SettingsDep) -> RateOut:
    """外の API は await で呼ぶ。止まる requests は、async def の中で使わない。"""
    token = settings.rate_api_key.get_secret_value()
    async with httpx.AsyncClient(timeout=settings.rate_timeout_s) as client:
        response = await client.get(f"{settings.rate_api_url}/{currency}",
                                    headers={"Authorization": f"Bearer {token}"})
    response.raise_for_status()
    return RateOut.model_validate_json(response.content)
