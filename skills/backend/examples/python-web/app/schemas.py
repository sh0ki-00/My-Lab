"""注文の API の入力と応答の形。入力のモデルは、知らない欄を受けたら 422 で断る。"""
from pydantic import BaseModel, ConfigDict, Field

SKU_MAX_CHARS = 32
QTY_MAX = 99
LINES_MAX = 50


class OrderLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=SKU_MAX_CHARS)
    qty: int = Field(ge=1, le=QTY_MAX)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[OrderLine] = Field(min_length=1, max_length=LINES_MAX)


class OrderOut(BaseModel):
    """応答の欄。DB の行にある原価や作った人の欄は、ここに無いので返らない。"""

    order_no: str
    total_yen: int


class RateOut(BaseModel):
    currency: str
    yen_per_unit: float
