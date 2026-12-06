# 負例: pyweb-check が決まりごとに落とす FastAPI のアプリ（架空）。値はどれも作り物で、本物の鍵ではない。
import os
import time

import requests
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

API_TOKEN = "fake-tok"  # [秘密]（semgrep の規則に当たらない 12 字未満の作り物）
SERVICE_NAME = os.getenv("SERVICE_NAME", "orders")  # [設定] の WARN

app = FastAPI(debug=True)  # [debug]
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)  # [CORS]


@app.post("/orders")
def create_order(body: dict[str, int]) -> None:  # [入力]
    del body


@app.post("/carts")
async def create_cart(request: Request) -> None:
    await request.json()  # [入力]


@app.get("/orders")
def list_orders():  # [応答]
    return []


@app.get("/rates")
async def read_rates() -> None:
    requests.get("https://rates.example.com", timeout=3)  # [非同期]
    time.sleep(1)  # [非同期]
