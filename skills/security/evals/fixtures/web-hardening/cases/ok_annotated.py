# 期待: PASS
"""誤って落ちない例: 理由つきの注釈と、docstring の中の語。

response.set_cookie("sid", sid) や allow_origins=["*"] は、この docstring の中なので見ない。
"""
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["https://shop.example.invalid"], allow_credentials=True)


def embed(response: Response, token: str) -> None:
    # web-hardening-check-ok: 別のサイトの iframe に埋める決済の部品で、SameSite=None が要るため
    response.set_cookie("embed", token, secure=True, httponly=True, samesite="none")


def login(response: Response, session_id: str) -> None:
    response.set_cookie("__Host-sid", session_id, secure=True, httponly=True, samesite="strict", path="/")
