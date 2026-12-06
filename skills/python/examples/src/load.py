"""カートの取得。外への呼び出しに timeout を付け、例外は元の例外を残して投げ直す。"""
import json
from urllib.error import URLError
from urllib.request import urlopen

from cart import Cart
from config import TIMEOUTS
from parse import ParseFailure, parse_cart


class CartLoadError(Exception):
    """カートを取得できなかった。"""


def load_cart(url: str) -> Cart:
    if not url.startswith("https://"):
        raise CartLoadError("https のほかの宛先は呼ばない")
    try:
        with urlopen(url, timeout=TIMEOUTS.orders_s) as response:
            raw: object = json.load(response)
    except (URLError, json.JSONDecodeError) as err:
        raise CartLoadError("カートを取得できなかった") from err
    parsed = parse_cart(raw)
    if isinstance(parsed, ParseFailure):
        raise CartLoadError(parsed.reason)
    return parsed
