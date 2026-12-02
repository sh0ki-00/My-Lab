# 注文の一覧の API のイメージの完成例。sha256 の値と版はすべて架空（本番では docker buildx imagetools inspect で取った値を書く）。
# 作る段で依存を入れ、動かす段は作った物だけを COPY --from で受け取る。
FROM python:3.13-slim@sha256:1111111111111111111111111111111111111111111111111111111111111111 AS build
WORKDIR /src
COPY requirements.lock ./
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir --require-hashes -r requirements.lock
COPY order_list_api/ ./order_list_api/

FROM python:3.13-slim@sha256:2222222222222222222222222222222222222222222222222222222222222222
ENV PYTHONUNBUFFERED=1 PATH=/venv/bin:$PATH
WORKDIR /app
COPY --from=build /venv /venv
COPY --from=build /src/order_list_api /app/order_list_api
COPY entrypoint.sh /app/entrypoint.sh
USER 10001:10001
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python3", "-m", "order_list_api", "--port", "8080"]
