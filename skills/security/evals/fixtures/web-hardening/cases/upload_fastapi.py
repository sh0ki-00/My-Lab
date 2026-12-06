# 期待: WARN アップロード
"""負例: FastAPI で、受け取るファイルの種類と大きさを確かめない。"""
from fastapi import FastAPI, UploadFile

app = FastAPI()


@app.post("/receipts")
async def receive(file: UploadFile) -> dict[str, str]:
    body = await file.read()
    return {"name": str(len(body))}
