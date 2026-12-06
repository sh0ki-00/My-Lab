# 負例: pyweb-check が落とすか WARN にする Django のビュー（架空）。
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from orders.models import Order


@csrf_exempt  # [CSRF] の WARN
def find_order(request: HttpRequest) -> JsonResponse:
    order_no = request.GET.get("no", "")
    rows = Order.objects.raw(f"SELECT * FROM orders_order WHERE order_no = '{order_no}'")  # [SQL]
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM orders_order WHERE order_no = '%s'" % order_no)  # [SQL]
    recent = Order.objects.extra(where=["created_at > now() - interval '1 day'"])  # [SQL] の WARN
    return JsonResponse({"count": len(list(rows)) + recent.count()})
