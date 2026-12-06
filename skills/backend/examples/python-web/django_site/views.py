"""ログインした利用者の注文の合計を、SQL で数える。値は params で渡し、SQL を文字列で組み立てない。"""
from datetime import date
from http import HTTPStatus

from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

EPOCH = "1970-01-01"
TOTAL_SQL = (
    "SELECT COALESCE(SUM(amount_yen), 0) FROM orders_order "
    "WHERE customer_id = %s AND created_at >= %s"
)


@require_GET
@login_required
def my_total(request: HttpRequest) -> JsonResponse:
    """利用者は URL ではなく、確かめたセッションから取る。他人の合計は数えられない。"""
    try:
        since = date.fromisoformat(request.GET.get("since", EPOCH))
    except ValueError:
        return JsonResponse({"code": "INVALID_SINCE"}, status=HTTPStatus.BAD_REQUEST)
    with connection.cursor() as cursor:
        cursor.execute(TOTAL_SQL, [request.user.pk, since])
        row = cursor.fetchone()
    total_yen = int(row[0]) if row else 0
    return JsonResponse({"totalYen": total_yen})
