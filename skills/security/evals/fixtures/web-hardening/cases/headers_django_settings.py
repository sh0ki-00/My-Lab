# 期待: FAIL ヘッダー
"""負例: Django の設定で、nosniff と HSTS を切っている。"""
SECURE_CONTENT_TYPE_NOSNIFF = False
SECURE_HSTS_SECONDS = 0
