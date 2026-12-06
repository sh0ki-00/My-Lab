"""雛形: FastAPI に、守りのヘッダー・Cookie・CORS・取得の宛先・受け取りの決まりを付ける。

決まりは skills/security/references/web-hardening.md にある。<> の所を、プロジェクトの値に替える。
JSON だけを返す API なので、CSP は何も読み込ませない形（default-src 'none'）にする。
"""
from __future__ import annotations

import secrets
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware

HSTS_MAX_AGE_S = 63072000
MAX_UPLOAD_BYTES = 5242880
CHUNK_BYTES = 65536
FORM_OVERHEAD_BYTES = 65536  # 欄の名前と区切りの分の余り
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES
UPLOAD_PATH = "/uploads"
FETCH_TIMEOUT_S = 3.0
ALLOWED_ORIGINS = ["https://<画面の origin>"]
ALLOWED_HOSTS = frozenset({"<取りに行ってよいホスト>"})
ALLOWED_TYPES = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff"}
SECURITY_HEADERS = {
    "Strict-Transport-Security": f"max-age={HSTS_MAX_AGE_S}; includeSubDomains",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-store",
}

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_credentials=True,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.middleware("http")
async def limit_upload_body(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """本文を読む前に、Content-Length で大きすぎる受け取りを断る。

    UploadFile は、関数に届く前に本文を全部読み終えている。長さの無い要求（chunked）は、前段のプロキシの本文の上限で止める。
    """
    if request.url.path != UPLOAD_PATH:
        return await call_next(request)
    length = request.headers.get("content-length", "")
    if not length.isdigit() or int(length) > MAX_REQUEST_BYTES:
        return Response(status_code=413)
    return await call_next(request)


# 守りのヘッダーの中間処理を後に登録し、外側に置く。413 の応答にもヘッダーが付く。
@app.middleware("http")
async def add_security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def start_session(response: Response) -> str:
    session_id = secrets.token_urlsafe(32)
    response.set_cookie("__Host-sid", session_id, secure=True, httponly=True, samesite="strict", path="/")
    return session_id


async def fetch_from_allowed_host(raw_url: str) -> httpx.Response:
    parts = urlsplit(raw_url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise HTTPException(status_code=400, detail="許していない宛先")
    async with httpx.AsyncClient(follow_redirects=False, timeout=FETCH_TIMEOUT_S) as client:
        return await client.get(raw_url)


async def read_limited(file: UploadFile) -> bytes:
    """ファイルの欄だけで MAX_UPLOAD_BYTES を超えたら、そこで止める（要求の全体は limit_upload_body が先に断る）。"""
    body = bytearray()
    while chunk := await file.read(CHUNK_BYTES):
        body.extend(chunk)
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="大きすぎる")
    return bytes(body)


@app.post(UPLOAD_PATH)
async def receive(file: UploadFile) -> dict[str, str]:
    body = await read_limited(file)
    head = ALLOWED_TYPES.get(file.content_type or "")
    if head is None or not body.startswith(head):
        raise HTTPException(status_code=415, detail="許していない種類")
    return {"name": secrets.token_hex(16)}
