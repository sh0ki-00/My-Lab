"""GraphQL のサーバー（Strawberry）の雛形。

本番では introspection を閉じ、深さ・別名の数・字句の数の上限を入れ、まとめての問い合わせは件数を絞る。
上限の値は、計画の問い合わせの表で決めた数にそろえる。決まりは skills/backend/references/graphql-grpc.md にある。
"""
from __future__ import annotations

import os

import strawberry
from strawberry.extensions import DisableIntrospection, MaxAliasesLimiter, MaxTokensLimiter, QueryDepthLimiter
from strawberry.schema.config import StrawberryConfig

MAX_DEPTH = 8
MAX_ALIASES = 15
MAX_TOKENS = 2000
MAX_BATCH_OPERATIONS = 5
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
IS_PRODUCTION = os.environ.get("APP_ENV") == "production"


@strawberry.type
class Order:
    order_id: str
    total_yen: int


def load_orders(limit: int) -> list[Order]:
    """注文を読む。雛形では空を返す。計画の問い合わせの表どおり、1 回の SQL で limit 件まで読む。"""
    del limit
    return []


@strawberry.type
class Query:
    @strawberry.field
    def orders(self, first: int = DEFAULT_PAGE_SIZE) -> list[Order]:
        """注文の一覧。first は MAX_PAGE_SIZE で頭を打つ。"""
        return load_orders(limit=min(first, MAX_PAGE_SIZE))


EXTENSIONS = [
    QueryDepthLimiter(max_depth=MAX_DEPTH),
    MaxAliasesLimiter(max_alias_count=MAX_ALIASES),
    MaxTokensLimiter(max_token_count=MAX_TOKENS),
]
if IS_PRODUCTION:
    EXTENSIONS.append(DisableIntrospection())

schema = strawberry.Schema(
    query=Query,
    extensions=EXTENSIONS,
    config=StrawberryConfig(batching_config={"max_operations": MAX_BATCH_OPERATIONS}),
)
