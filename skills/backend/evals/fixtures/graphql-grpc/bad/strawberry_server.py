"""負例: introspection を閉じず、深さと重さの上限が無く、まとめての問い合わせに件数の上限が無い。"""
import strawberry
from strawberry.schema.config import StrawberryConfig


@strawberry.type
class Query:
    @strawberry.field
    def ping(self) -> str:
        return "pong"


schema = strawberry.Schema(query=Query, config=StrawberryConfig(batching_config={}))
