# 完成例: 注文の API の .proto を壊さずに直し、GraphQL のサーバーに上限を入れる

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた、注文の API の完成例です。gRPC の .proto の 2 つの版と、GraphQL のスキーマとサーバーがあります。
> 2. .proto は、割引の券の欄と保留の状態を消し、番号と名前を reserved に入れました。GraphQL は一覧に first か limit を置きます。
> 3. この置き場は `graphql-grpc-check.sh --all` で FAIL 0・WARN 0 です。ただ、buf は入っていないので回していません。

## 1. ファイルと決まりの対応

完成例は、5 つのファイルです。決まりの番号は `../../references/graphql-grpc.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `orders.proto.before` | .proto の 1 版目。割引の券の欄 coupon_code（6）と、保留の状態（4）がある | 1、2 |
| `proto/shop/orders/v1/orders.proto` | .proto の 2 版目。6 と 4 を消して reserved に入れ、新しい欄を番号 7 で足した | 1〜5 |
| `schema.graphql` | GraphQL のスキーマ。一覧には first か limit を置き、店の一覧だけを注釈で許した | 6 |
| `yoga-server.ts` | GraphQL Yoga のサーバー。introspection を本番で閉じ、深さ・費用・別名とまとめての件数に上限を入れた | 7〜10 |
| この文書 | 完成例の説明 | — |

1 版目の拡張子を .proto にしなかったのは、buf が同じ置き場の 2 つの版を、同じ名前の型の重なりと読むからです。上限の値はどれも置いた値で、深さ 8・費用 3000・別名 15・まとめての件数 5 にしました。破った書き方は `../../evals/fixtures/graphql-grpc/` にあります。

## 2. 直す前と直したあと

.proto の直し方は 2 つです。割引の券は、注文 1 件に複数を付けたいという要望で、単数の欄から一覧に変えます。型を変えると送る中身が壊れるので、古い欄は消し、新しい欄を足しました。

```proto
// 直す前（1 版目）
string coupon_code = 6;

// 直したあと（2 版目）
reserved 6;
reserved "coupon_code";
repeated string coupon_codes = 7;
```

番号 6 を reserved に入れないと、後から足す欄に 6 が使われます。古い呼び手は、その欄を割引の券と読み違えます。名前も入れるのは、JSON の形で送る呼び手が欄を名前で読むからです。

GraphQL のサーバーは、上限を GraphQL Armor の部品でまとめて入れました。深さは 8 段、費用は 3000 で、1 回の要求に並べる問い合わせは 5 件までです。introspection は、本番でだけ閉じます。

## 3. 検査の結果

完成例の置き場を全体で見た出力と、2 つの版を比べた出力です。2026-12-06 にこの作業ツリーで回し、buf は無い環境でした。

```text
$ bash skills/backend/scripts/graphql-grpc-check.sh --all skills/backend/examples/graphql-grpc
INFO [道具] buf が入っていない。buf lint と buf breaking は回さず、この検査の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS graphql-grpc-check (FAIL 0、WARN 0、見た行 161、ファイル 3、範囲 全体)
$ bash skills/backend/scripts/graphql-grpc-check.sh --compare skills/backend/examples/graphql-grpc/orders.proto.before skills/backend/examples/graphql-grpc/proto/shop/orders/v1/orders.proto
RESULT: PASS graphql-grpc-check (FAIL 0、WARN 0、見た行 64、ファイル 1、範囲 比較 skills/backend/examples/graphql-grpc/orders.proto.before)
```

比べる向きを逆にすると、reserved を外したことになり、[reserved] と [番号の変更] で落ちます。この 2 つの比較は、検査の自己試験が毎回確かめます。

確かめていない点は 2 つあります。buf lint と buf breaking は回していません。Yoga のサーバーも、部品を入れて動かしてはいません。部品の設定の書き方のうち、文書で確かめていない物は、参考資料の 10 節に並べました。
