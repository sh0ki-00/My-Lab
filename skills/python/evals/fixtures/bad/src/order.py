"""負例。決まりを 1 か所ずつ破ってある。py-check の試験の材料で、動かさない。"""
import os
import subprocess
from typing import Any
from urllib.request import urlopen

import requests


def total(items):
    return sum(items)


def describe(order: Any) -> str:
    return str(order)


COUNT: int = describe(1)  # type: ignore


def add(item: str, bucket: list[str] = []) -> list[str]:
    bucket.append(item)
    return bucket


def run(command: str) -> None:
    try:
        subprocess.run(command, shell=True, check=True)
        os.system(command)
    except:
        raise RuntimeError("失敗")


def calc(expression: str) -> object:
    return eval(expression)


def fetch(url: str) -> bytes:
    requests.get(url)
    return urlopen(url).read()
