# 期待: FAIL CORS
"""負例: FastAPI で、origin を * にして資格情報も許している。"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)
