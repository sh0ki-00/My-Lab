# 観測の計画の決め方

> **3 行でわかる要約**
> 1. 観測の計画（何を数え、どう追い、何を記録するか）を書くときの判断の表です。
> 2. 要求の流れは RED、資源は USE で測り、名前と単位は OpenTelemetry の名付けの決まりに合わせます。
> 3. 計画を書いたら `scripts/telemetry-check.sh` を通してください。生のパスの span は名指しで落ちます。

## 用語

この節は、資料に出る略語をまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 観測 | 外から見える出力だけで、中で何が起きたかを問えること。英語では observability |
| OpenTelemetry | 指標・追跡・ログを出す仕組みの公開の標準。名前の決まり（semantic conventions）を持つ |
| 指標 | 数を時間で集めたもの。英語では metric |
| ヒストグラム | 値を区切りごとに数える指標。分位（p99 など）をあとから出せる |
| span | 追跡の 1 区間。1 つの要求の中の 1 つの処理 |
| traceparent | 追跡の番号を次の段へ渡す HTTP の見出し。W3C の標準 |
| Baggage | 追跡と一緒に次の段へ渡す鍵と値の組。W3C の標準 |
| 広いイベント | 1 要求に 1 つ出す、欄の多い記録。あとから好きな欄で絞り込める |
| 値の種類 | 欄がとりうる値の数。英語では cardinality。利用者の id は多く、メソッドは少ない |
| UCUM | 単位の書き方の標準。秒は s、比は 1、数は {error} のように書く |

## RED と USE

この節は、何を測るかの選び方です。要求で動く物と、要求を支える資源とで、測る 3 つが違います。

| 型 | 当てる物 | 測る 3 つ |
|---|---|---|
| RED | 要求で動くサービス（API のルートごと） | 率（毎秒の要求）、エラー（失敗の数か割合）、時間（処理の時間の分布） |
| USE | 資源（CPU、メモリ、DB の接続の池、ディスク） | 使用率、飽和（待ちの列の長さ）、エラー |

RED の時間は平均で語らず、ヒストグラムから p99 を出します。USE の飽和は待ちの列の長さなので、使用率が 100% に届く前から詰まりを見せます。

## 名前と単位

この節は、指標と span の名前の決まりです。名前をそろえると、別のサービスの指標を同じ画面で並べられます。

| 決まり | 中身 |
|---|---|
| HTTP の処理時間 | `http.server.request.duration` のヒストグラム。単位は s、区切りは OpenTelemetry の既定 |
| 単位 | UCUM で書く。時間は s、比は 1、数は {request} のような波括弧。% と ms は使わない |
| 名前に単位を重ねない | `_seconds`、`_ms`、`_total`、`_percent` を名前に付けない |
| 指標の属性 | メソッド、ルート、状態番号のような値の種類の少ない欄だけ。利用者の id や生のパスは入れない |
| 値の種類の多い属性 | 下の表の名前（user_id、request_id、email など）を指標のラベルに入れたら FAIL。広いイベントの欄に入れる。出どころは『オブザーバビリティ・エンジニアリング』1 章（カーディナリティ）と 5 章（構造化イベント） |
| サーバーの span の名前 | 「メソッド ルート」の形（`GET /v1/orders/{orderId}`）。生のパスや問い合わせの文字列は入れない |
| span の状態 | サーバーの span は 5xx だけを Error にし、4xx は付けない（使う側の誤りなので） |

## 値の種類の多い属性

この節は、指標のラベルに入れない属性の名前の一覧です。指標は、ラベルの値の組ごとに系列を 1 本ずつ持ちます。値の種類の多い属性をラベルに入れると、系列の数が値の数だけ増え、集める費用が跳ね上がります。こうした属性は広いイベントの欄に入れ、あとから絞り込みます。

`scripts/telemetry-check.sh` は、名前を小文字に直し、camelCase と `.` と `-` を `_` に直してから比べます。`userId` も `user.id` も `user_id` として見ます。括弧の中の注記は見ません。表を変えたら、`telemetry_check.py` の `HIGH_CARD_NAMES` も同じに変えます。自己試験が食い違いを落とします。

| 属性の名前 | 値の種類が多い理由 |
|---|---|
| `user_id` | 利用者の数だけある |
| `enduser_id` | 利用者の数だけある（OpenTelemetry の enduser.id） |
| `customer_id` | 顧客の数だけある |
| `account_id` | 口座の数だけある |
| `member_id` | 会員の数だけある |
| `request_id` | 要求ごとに新しい |
| `trace_id` | 要求ごとに新しい |
| `span_id` | 処理ごとに新しい |
| `session_id` | ログインごとに新しい |
| `order_id` | 注文ごとに新しい |
| `cart_id` | かごごとに新しい |
| `device_id` | 端末の数だけある |
| `idempotency_key` | 書き込みごとに新しい。値は秘密でもある |
| `email` | 利用者の数だけある。個人の情報でもある |
| `email_address` | 同じ |
| `phone` | 利用者の数だけある。個人の情報でもある |
| `phone_number` | 同じ |
| `ip` | 接続元の数だけある |
| `ip_address` | 同じ |
| `client_ip` | 同じ |
| `client_address` | 同じ（OpenTelemetry の client.address） |
| `user_agent` | 端末と版の組の数だけある |
| `user_agent_original` | 同じ（OpenTelemetry の user_agent.original） |
| `url_full` | 生の URL。問い合わせの値の数だけある |
| `url_path` | 生のパス。番号の数だけある |
| `url_query` | 問い合わせの値の数だけある |

## 文脈とログ

この節は、段をまたいで追うための決まりです。どの段も同じ追跡の番号を持てば、1 つの要求を端から端までたどれます。

| 決まり | 中身 |
|---|---|
| 受け渡し | W3C の `traceparent` を、画面・API・DB の呼び出し・非同期の仕事のどの段にも渡す |
| Baggage | 次の段へ渡ってしまうので、鍵・氏名・連絡先などの秘密を入れない |
| ログ | 構造つき（JSON）で、trace_id と span_id を持つ |
| 広いイベント | 1 要求に 1 つ出し、利用者・契約者・版・機能の切り替えなど、値の種類の多い欄も入れる |
| 書かないもの | 氏名、住所、検索の語、鍵、冪等キーの値。広いイベントにもログにも書かない |

広いイベントは、指標に入れられない値の種類の多い欄を受け持ちます。指標は速く安く集め、「どの利用者のどの版で」は広いイベントで問います。

## 出典

この節は、決まりの根拠です。『Observability Engineering』は、本の紹介と著者が公開した文章の範囲で使いました。

| 資料 | 場所 |
|---|---|
| OpenTelemetry の HTTP の名付けの決まり（指標と span） | https://opentelemetry.io/docs/specs/semconv/http/ |
| OpenTelemetry の指標の名付けの一般の決まり（単位） | https://opentelemetry.io/docs/specs/semconv/general/metrics/ |
| OpenTelemetry の文脈の受け渡しと Baggage | https://opentelemetry.io/docs/concepts/context-propagation/ |
| W3C Trace Context | https://www.w3.org/TR/trace-context/ |
| RED method（Tom Wilkie、Grafana のブログ、2018） | https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/ |
| USE method（Brendan Gregg） | https://www.brendangregg.com/usemethod.html |
| Observability Engineering（Majors、Fong-Jones、Miranda、O'Reilly、2022） | 本の紹介の範囲 |
| チャリティー・メジャーズほか『オブザーバビリティ・エンジニアリング』（オライリー・ジャパン）1 章と 5 章 | 値の種類の多い属性をラベルでなく広いイベントに置くこと |
