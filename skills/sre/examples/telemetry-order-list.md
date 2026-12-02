# 観測の計画: 管理画面の注文一覧の API

> **3 行でわかる要約**
> 1. この計画は、注文一覧の API で何を数え、どう追い、何を記録するかを決めます。数値はすべて架空です。
> 2. ルートごとに RED、資源ごとに USE を測り、名前と単位は OpenTelemetry の名付けの決まりに合わせます。
> 3. 追跡の番号は画面から DB まで渡し、1 要求に 1 つの広いイベントを出します。秘密は Baggage にもログにも入れません。

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-02 |
| 書いた役割 | SRE |
| 数値 | 区切り・予算・上限はすべて架空。見本の API では測っていない |
| 対象 | 見本の API（samples/api）の 4 つのルートと、その DB |
| 結ぶ文書 | SLO（利用者に約束する信頼性の目標）定義書 `slo-order-list.md`、設計と実装計画 `../../backend/examples/backend-plan-order-list.md` |
| 置き場 | 本番の案件では tmp/flow/admin-orders/telemetry.md |

## 用語

この節は、計画に出る略語をまとめます。詳しい決まりは、スキルの references にある観測の資料にあります。

| 用語 | 意味 |
|---|---|
| RED | 要求の率（Rate）・エラー（Errors）・時間（Duration）の 3 つ |
| USE | 資源の使用率（Utilization）・飽和（Saturation）・エラー（Errors）の 3 つ |
| span | 追跡の 1 区間。1 つの要求の中の 1 つの処理 |
| traceparent | 追跡の番号を次の段へ渡す HTTP の見出し。W3C の標準 |
| 広いイベント | 1 要求に 1 つ出す、欄の多い記録 |

## 対象と流れ

この節は、観測する要求の通り道です。画面から API と DB までの 3 段を、同じ追跡の番号でつなぎます。

```mermaid
flowchart LR
  B["管理画面"] -- "traceparent" --> A["注文の API"]
  A -- "追跡の番号を SQL の注記に" --> D[("PostgreSQL")]
  A -- "指標・span・広いイベント" --> C["観測の集め先"]
```

図の読み方: 矢印は要求の向きで、ラベルは渡す追跡の情報です。API は 3 種類の記録を集め先へ送ります。

## RED（要求の率・エラー・時間）

この節は、ルートごとに測る 3 つの数です。時間は平均で語らず、ヒストグラムから p99 を出して性能予算と比べます。

| 対象 | 率 | エラー | 時間 |
|---|---|---|---|
| `GET /v1/orders` | 毎秒の要求の数（`http.server.request.duration` の件数） | 5xx の割合。4xx は別に数え、SLO には入れない | `http.server.request.duration` の p99。予算 300ms |
| `GET /v1/orders/{orderId}` | 同じ | 同じ | 同じ指標の p99。予算 200ms |
| `POST /v1/orders/ship` | 同じ | 同じ。409 と 422 の数も別に見る | 同じ指標の p99。予算 500ms |
| `POST /v1/orders/cancel` | 同じ | 同じ。409 と 422 の数も別に見る | 同じ指標の p99。予算 500ms |

## USE（資源の使用率・飽和・エラー）

この節は、要求を支える資源ごとの 3 つの数です。飽和は待ちの列の長さで、使用率が上がりきる前の詰まりを見せます。

| 資源 | 使用率 | 飽和 | エラー |
|---|---|---|---|
| API の CPU | `process.cpu.utilization`（単位 1） | 処理を待つ要求の数（`http.server.active_requests`） | 予期しない例外の数（広いイベントの exc） |
| API のメモリ | `process.memory.usage` と上限の比 | GC の時間の割合 | メモリ不足での再起動の数 |
| DB の接続の池 | 使用中の接続の数 ÷ 池の大きさ（`db.client.connection.count`） | 接続を待つ時間（`db.client.connection.wait_time`） | 接続を取れずに打ち切った数 |
| PostgreSQL のディスク | 使った量 ÷ 容量 | 書き込みの待ちの列の長さ | 書き込みの誤りの数 |

## 指標

この節は、API が出す指標の名前・種類・単位・属性です。属性には値の種類の少ない欄だけを置き、利用者の id や生のパスは広いイベントへ回します。

| 名前 | 種類 | 単位 | 属性 |
|---|---|---|---|
| `http.server.request.duration` | ヒストグラム（区切りは OpenTelemetry の既定） | s | http.request.method、http.route、http.response.status_code、error.type |
| `http.server.active_requests` | 増減する数 | {request} | http.request.method、http.route |
| `db.client.operation.duration` | ヒストグラム | s | db.operation.name、db.collection.name |
| `db.client.connection.count` | 増減する数 | {connection} | db.client.connection.state |
| `orders.list.rows` | ヒストグラム | {row} | http.route |

## 追跡（span）

この節は、1 つの要求の中で作る span です。サーバーの span の名前は「メソッド ルート」の形にし、注文の番号のような生のパスは入れません。

| span | 種類 | 名前 | 状態 |
|---|---|---|---|
| 一覧を返す | サーバー | `GET /v1/orders` | 5xx だけ Error |
| 1 件を返す | サーバー | `GET /v1/orders/{orderId}` | 5xx だけ Error |
| 出荷を指示する | サーバー | `POST /v1/orders/ship` | 5xx だけ Error |
| 取り消す | サーバー | `POST /v1/orders/cancel` | 5xx だけ Error |
| SQL を 1 本流す | クライアント | `SELECT orders`（操作と表の名前） | 誤りか打ち切りなら Error |

状態は、サーバーの span では 5xx だけを Error にし、4xx は付けません。4xx は使う側の誤りで、API の失敗ではないからです。SQL の文の本文は span に入れず、操作と表の名前だけにします。

## 文脈の受け渡し

この節は、段をまたいで追跡の番号を渡す決まりです。画面は W3C の `traceparent` を付けて呼び、API は受けた番号で span を作り、DB の呼び出しにも同じ番号を渡します。

| 段 | 渡し方 |
|---|---|
| 画面 → API | `traceparent` の見出し。無いか規格で無効なら API が作り直す |
| API → PostgreSQL | クライアントの span を子にし、SQL の注記に trace_id を入れる |
| API → 非同期の仕事 | 仕事の記録に `traceparent` の値を入れて渡す（今は非同期の仕事が無い） |

| Baggage の鍵 | 中身 |
|---|---|
| `app.release` | 画面の版の名前 |

Baggage は次の段へそのまま渡るので、鍵・氏名・連絡先などの秘密は入れません。利用者の id も Baggage には入れず、広いイベントの欄で持ちます。

## ログ

この節は、ログの形です。ログは構造つき（JSON）で 1 行 1 件にし、どの行も追跡の 2 つの ID を持ちます。

| 欄 | 中身 |
|---|---|
| ts | UTC の時刻 |
| severity | 重さ（INFO、WARN、ERROR） |
| trace_id | 追跡の番号。エラーの本文と見出し `X-Trace-Id` と同じ値 |
| span_id | そのログを出した span の番号 |
| msg | 決まった語の短い文。値は別の欄に置く |

## 広いイベント

この節は、1 要求に 1 つ出す広いイベントの欄です。指標に入れられない値の種類の多い欄を、ここで持ちます。

| 欄 | 値の種類 | 例 |
|---|---|---|
| http.route | 少ない | `/v1/orders/{orderId}` |
| http.response.status_code | 少ない | 200 |
| duration | 多い | 0.0028 |
| user.id | 多い | u-takagi |
| shop.id（契約者） | 多い | s1 |
| service.version（版） | 少ない | 2026.12.02-1 |
| feature.flags | 少ない | list-v2=on |
| sql.count | 少ない | 7 |
| rows | 多い | 100 |
| trace_id | 多い | 32 桁の 16 進数 |

書かないものは、氏名、住所、郵便番号、検索の語、鍵、冪等キーの値です。広いイベントにもログにも書かず、試験で 1 字も出ないことを確かめます。

## 未確定

この節は、まだ決まっていないことです。決める役割と一緒に並べます。

| # | 未確定のこと | 決める役割 |
|---|---|---|
| 1 | 観測の集め先（自前で持つか、外のサービスを使うか）と保持の期間 | インフラ |
| 2 | 広いイベントの間引きの割合（全件か、エラーだけ全件か） | SRE とインフラ |
| 3 | 画面の span と、画面の操作の時間の指標 | フロントエンド |
