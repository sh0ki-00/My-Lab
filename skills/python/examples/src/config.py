"""API ごとの打ち切りの時間。辞書を持ち回らず、変えられないクラスで持つ。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ApiTimeouts:
    orders_s: float = 3.0
    stock_s: float = 1.5


TIMEOUTS = ApiTimeouts()
