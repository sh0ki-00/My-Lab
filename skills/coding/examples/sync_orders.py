"""完成例: 注文の写しを送る。握りつぶさずに投げ直し、単位を名前に入れる。"""
import logging

TIMEOUT_MS = 3000
MAX_ATTEMPTS = 3

log = logging.getLogger(__name__)


class SyncError(Exception):
    """送り先が受け取らなかった。呼び出し側が再送を決める。"""


def send_orders(orders, client):
    """注文を 1 件ずつ送り、送れた件数を返す。送れない注文が 1 件でもあれば SyncError を投げる。"""
    if not orders:
        return 0
    sent_count = 0
    for order in orders:
        send_one(order, client)
        sent_count += 1
    return sent_count


def send_one(order, client):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            client.post(order, timeout_ms=TIMEOUT_MS)
            return
        except ConnectionError as err:
            # 回線の切れは一時的なことが多いので、決めた回数までは送り直す。
            log.warning("送り直し %s 回目: %s", attempt, err)
    raise SyncError(f"注文 {order['id']} を送れない")
