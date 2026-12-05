# 契約とエラーと冪等の決め方

> **3 行でわかる要約**
> 1. API の契約・エラー・冪等キー・一括の書き込みを、どう決めるかの参考資料です。
> 2. 契約を先に OpenAPI 3.1 の JSON で書き、壊す変更は版を分けます。エラーは problem details の形で 4 点を持ち、書き込みは冪等キーを必須にします。
> 3. 計画を書くときに、この表で決めを確かめ、`scripts/contract-check.sh` を通してください。

## 契約を先に書く

契約は、画面と API が同じ形を見るための約束です。コードより先に OpenAPI 3.1（API の形を書く国際的な書式）の JSON で書きます。YAML を読む道具が無い作業場でも、JSON なら標準の道具で検査できます。

| 決めること | 決め方 |
|---|---|
| 操作 | 画面の操作と 1 対 1。画面の 1 回の表示に要る物は、1 回の要求で返す |
| 応答の欄 | 画面の要素表から逆に決める。件数と利用者とサーバーの時刻は一覧と同じ応答に入れる |
| 時刻 | UTC の RFC 3339。固定幅の文字列で保存し、文字列の大小と時刻の前後を一致させる |
| 金額 | 円の整数。小数で持たない |
| 版 | パスの頭に `/v1`。壊す変更は `/v2` を足し、旧版の呼び出しが 0 回になってから消す |

## 壊す変更と壊さない変更

壊す変更とは、今の呼び手がそのままでは動かなくなる変更です。検査は 6 種類を落とし、足すだけの変更は通します。

| 変更 | 壊すか | 理由 |
|---|---|---|
| 操作の削除 | 壊す | 呼び手の要求が 404 になる |
| 応答の欄の削除 | 壊す | 呼び手が読む欄が消える |
| 必須の入力の追加 | 壊す | 今の要求が 400 になる |
| 型の変更 | 壊す | 呼び手の型の検証が落ちる |
| 列挙値の削除 | 壊す | 今の値を送ると 400 になり、受け手の分岐が外れる |
| 応答の状態番号の削除 | 壊す | 呼び手のエラーの分岐が外れる |
| 任意の引数、応答の欄、状態番号の追加 | 壊さない | 呼び手は知らない欄を読み飛ばす |

## エラーの 4 点

エラーの本文は、分類・原因・対処・追跡番号の 4 点とコードを必ず持ちます。画面は文をコードの鍵から引き、追跡番号を「お問い合わせ番号」として出します。

| 欄 | 中身 | 例 |
|---|---|---|
| code | 画面仕様のエラー表と同じ名前 | ORDER_NOT_FOUND |
| category | 分類。auth、permission、validation、not_found、conflict、upstream、internal | not_found |
| cause | 原因。何が起きたか | この注文は見つかりませんでした |
| action | 対処。どうすればよいか | 注文番号を確かめて、一覧から開き直してください |
| traceId | 追跡番号。ログと見出しと同じ | 32 桁の 16 進数 |

## 一覧の送り

一覧は起点の送りにします。OFFSET（先頭から数えて飛ばす送り方）は、取得の間に行が動くと行を飛ばします。起点は中身を読ませない文字列にし、API の鍵で署名します。署名が無いと、画面や攻撃者が組み立てた起点で別の群へ飛べます。`limit` に上限を付けます。

| 決め | 中身 |
|---|---|
| 起点 | 並び順の列を全部（例: 群・受注日時・番号）。最後の行の値から次を取る |
| 上限 | `limit` の maximum を契約に書く。見本は 100 |
| 次の起点 | 応答の `nextCursor`。最後なら null |
| 起点が古くなる時 | 群が日付で決まるなら、起点を日付に結びつけ、日付が変わったら 400 にする。送りの途中で群が前に戻った行は、最初の頁の時刻からの `since` で届ける。起点の送りだけで「行を飛ばさない」とは書かない |
| 変化の取得 | `since` にサーバーの時刻を渡し、変わった行だけを返す。行が変わったら必ず進む印（DB のトリガーが進める changed_at）で数える。済や取消の時刻で数えると、取り消しの戻しなどが抜ける。サーバーの時刻は changed_at と同じ DB の時計で取る。重ね幅は、その表を書く全部の DB の利用者の取引の上限より長くし、上限は DB の側で掛ける。一覧のサーバーの時刻は、行を読んだ文と同じ文で取る。`since` には窓（例: 15 分）を付け、古い時刻は 400 にする。窓が無いと、鍵 1 本で店の全履歴をたどれる。返すのは、どの書き手の変更でも変わった行で、済の行だけではない |
| 引数の読み方 | 空の値、同じ引数の重ね、= の無い引数、契約に無い引数は、黙って捨てずに 400。標準の読み方（parse_qs）は空の値を捨てる |

## 冪等キーと一括の書き込み

書き込みは冪等キーを必須にします。キーは店と利用者ごとに分けて保持し、期間を過ぎたら消します。同じキーで違う内容が来たら 422 を返し、何も書きません。冪等キーの行は、注文の行を読む前に先に入れます。同じキーの 2 本目は、その INSERT で 1 本目のコミットを待ち、主キーの重複で失敗します。行を先に読むと、行の鍵で待つ DB では古い行を読んだまま更新が 0 行になり、500 を返します。

一括の書き込みは、条件つきの UPDATE の 1 文で書ける行だけを書き、書けた行を RETURNING で受けます。書けなかった行は、そのあとで読んで行ごとの結果に分けます。先に読んでから書くと、行の鍵で待つ DB では 2 人目の更新が 0 行になり、500 になります。先に済の行や、状態が合わない行は書きません。途中で失敗したら全部を戻し、どこまで書けたか分からない状態を作りません。

| 場面 | 応答 |
|---|---|
| 書けた行が 1 件以上 | 200。行ごとの結果と件数の要約 |
| 全件が先に済 | 409。行ごとの結果つき |
| 書けた行が 0 件 | 409。行ごとの結果つき |
| 同じキーで同じ内容 | 最初の応答。見出し `Idempotent-Replayed: true` |
| 同じキーで違う内容 | 422 |

## Web API の 12 の決まり

契約は、次の 12 の決まりにもそろえます。どれも `scripts/contract-check.sh` が契約の JSON から機械で見ます。出どころは Google の AIP、Microsoft と Zalando の指針、RFC、IETF の草案、Pact です。

| # | 決まり | 検査の名前 | 出どころ |
|---|---|---|---|
| 1 | openapi は 3.1。info に title と version。operationId は全部の操作にあり、重ならない | [OpenAPI] | OpenAPI 3.1.0 |
| 2 | パスは小文字の kebab-case（`{orderId}` の引数と `v1` の版は除く） | [パス] | Zalando の指針 |
| 3 | 一覧は起点の送り。limit に上限（maximum）と既定値（default） | [起点の送り] | AIP-158 |
| 4 | 4xx と 5xx は application/problem+json で、type・title・status を必須にする。今のエラーの 4 点は error の欄に残す | [エラーの形] | RFC 9457 |
| 5 | エラーの code の一覧（enum）を契約に持ち、値は大文字の snake_case で 63 字まで | [エラーのコード] | AIP-193 |
| 6 | 書き込みは Idempotency-Key を必須にし、400（鍵が無い）・409（同じ鍵が処理中）・422（同じ鍵で違う内容）と、鍵の保持の期間を書く | [冪等キー] | IETF の Idempotency-Key の草案、Stripe |
| 7 | 202 で返す長い処理は、Retry-After と、処理の資源の Location か Operation-Location を返す | [長い処理] | AIP-151、Microsoft の指針 |
| 8 | PUT と PATCH は If-Match を受け、合わなければ 412。同じパスの GET は ETag を返す | [楽観ロック] | Microsoft の指針、RFC 9110 |
| 9 | PATCH の本文は application/merge-patch+json | [PATCH] | RFC 7396、Microsoft の指針 |
| 10 | 429 を返す操作は Retry-After を返す。RateLimit のヘッダーは草案と書いて使う | [回数の上限] | Zalando の指針、IETF の RateLimit の草案 |
| 11 | 版の決め方を持つ。全部のパスを /v1/ のような大きな版で始めるか、全部の操作に api-version の引数を置く | [版] | AIP-185、Microsoft の指針 |
| 12 | info.x-consumers に使う側の名前と契約の試験（contractTest）を書く。使う側ごとに Pact の契約を持ち、CI で配る前に can-i-deploy を回す（WARN） | [契約の試験] | Pact の文書 |

Idempotency-Key と RateLimit のヘッダーは、どちらも IETF の草案で、まだ RFC ではありません。版が変わったら、この表を見直します。

## CORS と資源の名前

契約は、次の 2 つの決まりにもそろえます。どちらも `scripts/contract-check.sh` が契約の JSON から機械で見ます。

| # | 決まり | 検査の名前 | 出どころ |
|---|---|---|---|
| 13 | 契約の頂上の `x-cors` の `allowOrigins` に、許す origin（スキーム・ホスト・ポートの組）を並べる。一覧が無いか空なら FAIL。`*` と `allowCredentials: true` の組も FAIL。ブラウザから呼ばない API は `browser: false` と理由の `reason` を書く | [CORS] | 『Web API: The Good Parts』4 章、Fetch Standard |
| 14 | 集まりの位置（`{orderId}` の直前と、一覧を返す GET の末尾）の資源の名前は、複数形の名詞にする | [複数形] | 『Web API: The Good Parts』2 章 |

OpenAPI 3.1 には、CORS（別の origin のページからブラウザが API を呼ぶための許可）を書く欄がありません。それでも契約に置きます。契約は、画面と API が同じ約束を見る場所だからです。設計と実装計画に書くと、契約の検査からは見えません。そこで、`info.x-consumers` と同じ拡張の欄（`x-` で始まる欄）で、契約の頂上に置きました。

`*` と資格情報（Cookie や認証の見出し）の組は、ブラウザが応答を捨てます。動かないうえに、許す相手も決まりません。`*` だけで資格情報の無い契約は WARN にとどめ、公開の読み取りに限って使えます。origin の値は Fetch Standard の比べ方に合わせ、パス・末尾の `/`・ホストの `*`・`null` を FAIL にします。

複数形の判定は、FAIL にして、例外の一覧を持つ形にしました。英語の綴りの規則だけでは、people や data のような不規則な複数形を単数と読み誤るからです。誤りは 2 つの一覧で防ぎます。

| 一覧 | 中身 | 置き場 |
|---|---|---|
| 不規則な複数形と数えない名詞 | people、children、data、media、criteria、indices、staff、info、metadata、feedback、equipment、software ほか | `backend_check.py` の `PLURAL_IRREGULAR` |
| s で終わる単数形 | status、alias、analysis、basis、bus、campus、canvas、virus ほか。ss で終わる語（address、class）も単数と読む | `backend_check.py` の `SINGULAR_S` |
| 契約ごとの例外 | 上の一覧に無い語（inventory など） | 契約の頂上の `x-plural-exceptions` |

WARN にしなかったのは、資源の名前が公開したあとに直せない約束だからです。誤って鳴ったときは、例外の一覧に語を足せば通り、足した語はレビューで見えます。検査は集まりの位置だけを見ます。`/v1/orders/ship` のような操作の語と、kebab-case の前の語（`line-items` の line）は問いません。

他人の資源に返す番号は、今の決まりのまま 404 で隠します。AIP-193 は、権限を先に見て 403 を返す形を勧めています。どちらも、資源が在るかを他人に教えない点は同じで、この一式は OWASP の API1 の考えに合わせて 404 を選びました（改善提案書 R-20261201-01 の問い 2）。

## 出典

決めの根拠にした資料です。

| 資料 | 使った所 |
|---|---|
| OpenAPI Specification 3.1.0（<https://spec.openapis.org/oas/v3.1.0>） | 契約の書式 |
| Google AIP-180「Backwards compatibility」（<https://google.aip.dev/180>） | 壊す変更の種類 |
| Google AIP-158「Pagination」（<https://google.aip.dev/158>） | 起点の送り |
| RFC 9457「Problem Details for HTTP APIs」（<https://www.rfc-editor.org/rfc/rfc9457>） | エラーの本文に原因と種類を持たせる考え |
| IETF「The Idempotency-Key HTTP Header Field」（<https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/>） | 冪等キーの見出しと 422 |
| Google AIP-193「Errors」（<https://google.aip.dev/193>）、AIP-151「Long-running operations」（<https://google.aip.dev/151>）、AIP-185「API Versioning」（<https://google.aip.dev/185>） | エラーのコード、長い処理、版（参照日 2026-12-01） |
| Microsoft Azure REST API Guidelines（<https://github.com/microsoft/api-guidelines/blob/vNext/azure/Guidelines.md>） | ETag と If-Match と 412、merge-patch、202 の Operation-Location（参照日 2026-12-01） |
| Zalando RESTful API Guidelines（<https://opensource.zalando.com/restful-api-guidelines/>） | パスの kebab-case、429 と Retry-After（参照日 2026-12-01。本文の一部を読んだ） |
| IETF「RateLimit header fields for HTTP」の草案（12 版） | 回数の上限のヘッダー（参照日 2026-12-01） |
| Pact の文書（<https://docs.pact.io/pact_broker/can_i_deploy>） | 使う側の契約の試験と can-i-deploy（参照日 2026-12-01） |
| 水野貴明『Web API: The Good Parts』（オライリー・ジャパン）2 章と 4 章 | 資源の名前の複数形、CORS の * と資格情報の組 |
| WHATWG Fetch Standard の CORS の節（<https://fetch.spec.whatwg.org/>） | origin の比べ方、* と資格情報の組をブラウザが許さないこと |
