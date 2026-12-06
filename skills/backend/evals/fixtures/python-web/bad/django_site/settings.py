# 負例: pyweb-check が落とす Django の設定（架空）。鍵は作り物。
DEBUG = True  # [debug]
SECRET_KEY = "not-a-real-secret-key"  # [秘密]
ALLOWED_HOSTS = ["*"]  # [ALLOWED_HOSTS]
INSTALLED_APPS = ["django.contrib.auth"]
