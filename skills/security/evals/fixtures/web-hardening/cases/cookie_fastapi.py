# 期待: FAIL Cookie
"""負例: FastAPI で、Cookie に Secure と SameSite が無い。"""
from fastapi import Response


def login(response: Response, session_id: str) -> None:
    response.set_cookie("sid", session_id, httponly=True)
