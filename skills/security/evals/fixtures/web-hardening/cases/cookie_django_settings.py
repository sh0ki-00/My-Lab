# 期待: FAIL Cookie
"""負例: Django の設定で、セッションの Cookie の Secure を切っている。"""
SESSION_COOKIE_SECURE = False
SESSION_COOKIE_HTTPONLY = True
