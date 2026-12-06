# 期待: WARN SSRF
"""負例: FastAPI で、引数の URL を一覧と照らさずに取りに行く。"""
import httpx
from fastapi import FastAPI

app = FastAPI()
TIMEOUT_S = 3.0


@app.get("/preview")
async def preview(url: str) -> dict[str, int]:
    reply = httpx.get(url, timeout=TIMEOUT_S)
    return {"status": reply.status_code}
