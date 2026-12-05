"""負例: 握りつぶし・コメントアウト・否定の真偽値・持ち主の無い FIXME で落ちる。"""
disable_retry = False


def send(orders, client):
    for order in orders:
        try:
            client.post(order)
        except Exception:
            pass
    # client.flush(orders)
    # FIXME: 件数を返す
    return None
