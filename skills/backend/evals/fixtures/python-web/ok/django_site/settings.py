"""誤って落ちない例。値は環境変数から読み、開発の手元だけの設定には理由の注釈を付ける。"""
import os

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"
ALLOWED_HOSTS = ["shop.example.com", "api.shop.example.com"]
SECRET_KEY_FALLBACKS = [os.environ.get("DJANGO_OLD_SECRET_KEY", "")]
INTERNAL_HOSTS = ["*"]  # 名前が ALLOWED_HOSTS ではないので見ない
SESSION_COOKIE_NAME = "sessionid"
TOKEN_TTL_SECONDS = 900
