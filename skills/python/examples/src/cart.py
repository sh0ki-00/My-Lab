"""カートの支払額。客の種類をクラスで分け、足し忘れを assert_never で止める。"""
from dataclasses import dataclass
from typing import assert_never

MEMBER_DISCOUNT_RATE = 0.1


@dataclass(frozen=True)
class Item:
    name: str
    price_yen: int
    qty: int


@dataclass(frozen=True)
class GuestCart:
    items: tuple[Item, ...]
    total_yen: int


@dataclass(frozen=True)
class MemberCart:
    items: tuple[Item, ...]
    total_yen: int


Cart = GuestCart | MemberCart


def payable_yen(cart: Cart) -> int:
    if not cart.items:
        return 0
    match cart:
        case GuestCart():
            return cart.total_yen
        case MemberCart():
            return round(cart.total_yen * (1 - MEMBER_DISCOUNT_RATE))
        case _:
            assert_never(cart)
