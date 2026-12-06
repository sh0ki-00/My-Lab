"""外から来た値を object で受け、形を確かめてから Cart にする。"""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from cart import Cart, GuestCart, Item, MemberCart


@dataclass(frozen=True)
class ParseFailure:
    reason: str


def as_mapping(value: object) -> Mapping[str, object] | None:
    if not isinstance(value, Mapping):
        return None
    if not all(isinstance(key, str) for key in value):
        return None
    # キーが全部 str だと上で確かめたので、型を言い直す
    return cast(Mapping[str, object], value)


def parse_item(raw: object) -> Item | None:
    fields = as_mapping(raw)
    if fields is None:
        return None
    name, price_yen, qty = fields.get("name"), fields.get("price_yen"), fields.get("qty")
    if not isinstance(name, str) or not isinstance(price_yen, int) or not isinstance(qty, int):
        return None
    return Item(name=name, price_yen=price_yen, qty=qty)


def parse_cart(raw: object) -> Cart | ParseFailure:
    fields = as_mapping(raw)
    if fields is None:
        return ParseFailure("カートが表の形ではない")
    raw_items = fields.get("items")
    if not isinstance(raw_items, list):
        return ParseFailure("items がリストではない")
    items = tuple(parse_item(entry) for entry in cast(list[object], raw_items))  # 要素の型は parse_item が確かめる
    if any(item is None for item in items):
        return ParseFailure("商品の形が違う")
    checked = tuple(item for item in items if item is not None)
    total_yen = sum(item.price_yen * item.qty for item in checked)
    kind = fields.get("kind")
    if kind == "member":
        return MemberCart(items=checked, total_yen=total_yen)
    if kind == "guest":
        return GuestCart(items=checked, total_yen=total_yen)
    return ParseFailure("kind が guest でも member でもない")
