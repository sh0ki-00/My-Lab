---
name: backend
description: 画面仕様と実装計画を受け取り、API の契約（OpenAPI 3.1）を先に決め、認可の型・冪等・エラーの 4 点・問い合わせの数・p99 の予算・移行・観測・流出経路の 6 つの出口を書いた設計と実装計画にする。既存の DB は実物から読む。落とす検査は、契約が contract-check、N+1 と p99 が query-count-check、計画が backend-plan-check、DB の辞書が data-dictionary-check、表と SQL が schema-check（RLS を含む）・sql-check・explain-check、キューとキャッシュが async-check・cache-check、個人情報の一覧が data-inventory-check、gRPC と GraphQL が graphql-grpc-check、FastAPI と Django が pyweb-check、ASP.NET Core が aspnet-check、EF Core が efcore-check、廃止の計画が deprecation-check。 Use when designing an API contract or backend plan (authorization, idempotency, pagination, error formats, migrations, queues, caching, personal data, row-level security), checking N+1 or breaking changes, reading an existing database, or writing ASP.NET Core or EF Core code. Triggers: RBAC, ABAC, ReBAC, 個人情報, テナント, RLS, キュー, outbox, DLQ, saga, キャッシュ, スキーマ, EXPLAIN, バックエンド, API, 契約, 認可, 冪等, ページング, 移行, 流出経路, 既存の DB, 廃止, Sunset, 版上げ, ASP.NET Core, Minimal API, EF Core, Entity Framework, DbContext, aspnet-check, efcore-check.
---

# backend — 契約・認可・冪等・移行を決めた計画を書き、検査で守られた API にする

## いつ使うか

秘書の受付票で依頼の型が「実装（API）」か「設計（データ）」のとき。画面仕様と実装計画を受けて API を作るとき、既存の API の契約を変えるとき、表を足すか既存のデータを移すときにも使う。画面の見た目と文言はデザイナー、網と鍵の置き場はインフラが決めるので、このスキルでは決めない。

既存の DB を読む調査とキャッチアップのときにも使う。そのときは `references/existing-data.md` の掴む順で実物の DB から読み、`templates/data-dictionary.md` の 6 つの記録に残す。

## 先に読むもの

- `.company/backend/CLAUDE.md`（ペルソナ）と `.company/DELIVERY.md`。
- 画面仕様 `tmp/flow/<件名>/screen-spec.md`（エラーの表と権限の表）と、実装計画 `tmp/flow/<件名>/frontend-plan.md`（API への要望とタイムアウト）。無ければ秘書に戻す。
- インフラの環境と秘密の置き場、セキュリティの脅威モデル、SRE の SLO。無ければ仮置きにし、未確定に書く。
- `references/contract-and-errors.md`（契約が先、壊す変更、エラーの 4 点、起点の送り、冪等キーと一括の書き込み）。
- `references/authz-and-exfil.md`（資源 1 件ごとの認可、404 で隠す、認可のモデルの 6 つの決まり、流出経路の 6 つの出口と図の描き方）。
- `skills/security/references/web-hardening.md`（Web の守りの 10 の決まり。Cookie の属性・CORS・守りのヘッダー・外の URL の取得・受け取るファイル）。雛形は `skills/security/templates/web-hardening/` に Express・Next.js・FastAPI の 3 つがある。
- `references/data-performance-ops.md`（N+1 を作らない、p99 と測定点、意味を変えない足し算の移行と版と段の表、1 要求 1 行のログ）。
- `skills/sre/references/reliability-patterns.md`（計画の「信頼性」の節の決まり。再試行は 1 つの層で 3 回まで。期限の残りを渡し、混んだら 503 で断る。縮退とスイッチ、2 つの確かめ）。
- `references/existing-data.md`（既存の DB を掴む順、問いの種類で裁く、罠の 10 の型、DB を読む線、調査の決まりと検査）。
- `references/async-and-cache.md`（キューとジョブとキャッシュの決まり。outbox、重複のキー、DLQ、saga、定期ジョブ、期限と消し方、HTTP のキャッシュ）。
- `references/privacy-and-tenancy.md`（個人情報の一覧、消す範囲と日数、漏れたときの知らせ、外国に渡す根拠、ログに書かない物の正、マルチテナントの RLS）。
- `references/schema-and-sql.md`（DB の設計と SQL の決まり。基準は PostgreSQL。型・鍵・制約、問い合わせと移行、分離レベルと時間の上限、実行計画、MySQL との差）。
- `skills/sql/SKILL.md`（問い合わせの書き方と例。SQL を書くか直すときに開く。三値論理・ウィンドウ関数・CASE 式・関係の割り算・木構造のデータの型がある。決まりの持ち主はこのスキルの検査）。
- `references/graphql-grpc.md`（gRPC と GraphQL の 10 の決まり。.proto の reserved・番号と型・版と、GraphQL の一覧の上限・introspection・深さと重さと batching の上限）。雛形は `templates/graphql-grpc/`、完成例は `examples/graphql-grpc/`。
- `references/python-web.md`（FastAPI と Django の 10 の決まり。入力と応答のモデル・async の中の止まる呼び出し・CORS・設定と秘密・Django の設定と SQL）。雛形は `templates/python-web/`、完成例は `examples/python-web/`。
- `references/aspnet-core.md`（ASP.NET Core の 18 の決まり。既定の認可・ミドルウェアの順・入力の検証・CORS・CSRF・秘密・HttpClient・要求の上限・ログ）。雛形は `templates/aspnet-core/`、完成例は `examples/aspnet-core/`。
- `references/ef-core.md`（EF Core の 15 の決まり。生の SQL・遅延読み込み・DbContext の寿命・マイグレーションの適用と列の消失・同時実行・実行戦略・絞る前の読み込み）。雛形は `templates/ef-core/`、完成例は `examples/ef-core/`。
- `references/deprecation-and-migration.md`（API と機能の廃止と、依存の大きな版上げの 7 つの決まり。呼び手の数え方、3 段と日付、Deprecation と Sunset の見出しほか）。雛形は `templates/deprecation-plan.md`、完成例は `examples/deprecation-plan-order-export.md`。
- `templates/`（計画の雛形 `backend-plan.md`、契約の雛形 `openapi-contract.json`）、`examples/`（注文一覧の計画、契約の 1 版目と壊した 2 版目）。見本の API は `samples/api/`。
- データの辞書の完成例 `examples/data-dictionary-messy-shop.md`（messy-shop で道具を回した辞書。検査は `--root samples/messy-shop` を付けて回す）。キャッチアップの効き目の試験（C-3）で messy-shop を読むセッションは、この完成例を開かない。

## 判断の観点

1. 契約が先か。入出力の形とエラーの表を JSON で決めてから作る。壊すなら版を分ける。世界の基準は Google の API 設計の指針（AIP-180、AIP-158）。エラーは application/problem+json（RFC 9457）で、Web API の 12 の決まりと、CORS と資源の名前（複数形）の 2 つの決まりは `references/contract-and-errors.md` にある。
2. 認可は資源 1 件ごとにサーバーで判定しているか。範囲は鍵から決め、他人の資源は 404 で隠す。基準は OWASP API Security Top 10 の API1。認可の型（役割・属性・関係）を理由つきで選び、既定は拒否にし、判定を 1 か所に集めて全部の要求で呼ぶ。関係の型の道具（OpenFGA など）は、役割の型で足りなくなってから入れる。基準は OWASP の Authorization Cheat Sheet と Top 10 2025 の A01。
3. 同じ要求には同じ答えか。書き込みは冪等キー、競合は版番号。一括は検証で分け、書く行は全件か無し。
4. 件数が増えても回数と時間は増えないか。問い合わせの数を件数の違うデータで数え、予算は p99 と測定点で書く。
5. どの段階で止めても壊れないか。足すのが先、消すのは別のリリース。どの出口からもデータが出ないか。
6. 表と SQL は基準どおりか。時刻は timestamptz、鍵は identity か UUIDv7、外部キーにインデックスと ON DELETE。値は束縛の引数で、一覧は keyset。Repeatable Read と Serializable は 40001 で再試行する。性能は EXPLAIN (ANALYZE, BUFFERS) で示す。基準は PostgreSQL の文書と Use The Index, Luke!。
7. 問い合わせと表は、`skills/sql/references/query-rules.md` の 9 つの決まりに沿うか。NULL は IS NULL か IS DISTINCT FROM で比べ、GROUP BY に無い列を素で選ばず、ORDER BY RANDOM() を使わず、INSERT に列名を書く。累計と順位はウィンドウ関数、同じ表の UNION は CASE 式にする（この 2 つは WARN）。表は年で分けず、番号つきの列を並べず、代わりの鍵の表にも業務の一意のキーを置く。出どころはミックの 2 冊と Karwin『SQL アンチパターン』。
8. gRPC と GraphQL も、契約と同じ考えで守っているか。.proto は消したフィールドの番号と名前を reserved に入れ、番号と型を変えない。壊すなら v2 の package を作る。GraphQL は一覧に件数の上限の引数を置き、本番で introspection を閉じる。深さ・重さ・まとめての件数にも上限を掛ける。出どころは OWASP の GraphQL Cheat Sheet、Proto Best Practices、AIP-180。
9. ASP.NET Core は既定で閉じ、EF Core は DB の側で絞っているか。既定は要認証にし、CORS は origin を並べ、ミドルウェアは決まった順に置く。問い合わせは DB の側で絞り、生の SQL は FromSql の補間で書く。改名のマイグレーションは RenameColumn にする。出どころは Microsoft の文書と OWASP の .NET Security Cheat Sheet。

## 手順

0. 既存の DB の数を調べる依頼で、地図（tmp/catchup/index.md）があるときは、データの節（辞書）が新しいかを先に見る。`scripts/schema-snapshot.sh` の --expect-hash で形を比べ、触る表を `scripts/data-profile.sh` で数え直す。数は `scripts/data-query.sh` の記録から出す。記録は tmp/flow/<件名>/queries.jsonl に置き、地図の記録には足さない。地図が無ければ、最初の返答で 1 行伝えて手順 1 へ進む。終わりの印: `scripts/data-dictionary-check.sh` が辞書と調査の文書で PASS。
1. 入力を読む。画面仕様のエラー表と権限表、実装計画の API への要望とタイムアウト。終わりの印: 要望の数とエラーコードの数を言える。
2. 契約を書く。`templates/openapi-contract.json` を写し、操作・応答の欄・エラー・冪等キー・起点の送り・CORS の許す origin（`x-cors`）を決める。終わりの印: `scripts/contract-check.sh <契約.json>` が PASS。gRPC か GraphQL の API なら、`templates/graphql-grpc/` を写し、`scripts/graphql-grpc-check.sh --base <ブランチ> <ディレクトリ>` を通す。
3. 要望に 1 件ずつ答える。断るなら理由と代わりの案を書く。エラーは画面仕様のコードと 1 対 1 にし、画面仕様に無いコードはデザイナーに文を頼む。
4. 認可を表にする。役割ごとに読む・書く・判定の場所。他人の資源は 404、役割の無い書き込みは 403。続けて「認可の決め」の表に、型と理由・既定は拒否・判定の場所・失敗のログの 3 項目（誰が・何に・何の操作）を書く。認可の試験は、役割ごと・他人の資源・役割なしの 3 種類で並べる。終わりの印: backend-plan-check の [認可の型] [既定] [認可の試験] [ログ] が出ない。
5. 冪等と同時の更新を決める。キーの保持の期間、同じキーで違う内容の 422、一括の書き込みの単位。
6. データと移行を決める。時刻は UTC、金額は整数。正の印や列の意味は変えず、新しい形は読むときに作る。移行は意味を変えない足し算にし、段ごとに止めたとき・戻し方・確かめ方を書く。足した物は移行のあいだ外さず、戻すのは新しい API の機能フラグと書き込みだけにする。足す物は旧い書き手の文を断らず、列の型を前提にしない。大きい表のインデックスは取引の外の CONCURRENTLY、制約は NOT VALID と VALIDATE に分ける。本番の形の SQL は本物の DB で流して確かめる。書き手と版を行に、段を列にした版と段の表を置き、旧と新の書き手が代わる代わる書く試験で升を回す。表の DDL は `scripts/schema-check.sh <DDL>`、移行の SQL は `scripts/sql-check.sh <移行>` を通す。複数のテナントで使う表は tenant_id と RLS（ENABLE と FORCE、USING と WITH CHECK）を DDL に書き、テナントは確かめたトークンからだけ取る。個人情報を持つ表があれば、`templates/data-inventory.md` で一覧を書き、`scripts/data-inventory-check.sh <一覧>` を通す。
7. 問い合わせの計画と性能予算を書く。操作ごとの SQL の数、p99 の予算と測定点、API 自身の打ち切り。トランザクションごとの分離レベルを書く。問い合わせは `scripts/sql-check.sh <SQL か実装>` を通し、性能の主張には `scripts/explain-check.sh <EXPLAIN の出力>` を通した出力を添える。キューかキャッシュを使うなら、`templates/async-cache.md` で非同期とキャッシュの計画を書き、`scripts/async-check.sh <計画>` と `scripts/cache-check.sh <計画> --contract <契約>` を通す。
8. 信頼性と観測を書く。外への呼び出しごとに期限・再試行・混んだときを表にし、縮退の版とスイッチ、生きているかと受け付けられるかの確かめを決める。観測は 1 要求 1 行の要約の項目、追跡番号、ログに書かないもの（決まりの正は `references/privacy-and-tenancy.md` のログの表。個人情報の一覧を書いたら、そのログの表を指す）。指標と span の名前は、SRE の観測の計画にそろえる。
9. 流出経路の図と 6 つの出口の表を書く。出口ごとに、この API での経路・守り・確認方法。終わりの印: 6 行が埋まった。
10. テストと段階と未確定を書く。受け入れ条件 1 件にテスト 1 本。段階ごとに止めたときの状態。
11. 検査を通す。`scripts/backend-plan-check.sh <計画>` と `tools/check-file.sh <計画>`。秘書が `editor` で読み手テスト（バックエンドからは呼べない）。
12. 承認のあとで実装する。契約のとおりに作り、段階ごとに `scripts/query-count-check.sh --plan <計画> --app <実装>` を回す。測った問い合わせの数と p99 を計画の表に写す。
   暗号を使う所は、`skills/crypto/SKILL.md` を開き、計画に暗号の表を置いてから書く。当たるのは、保存の暗号化・署名・トークンの乱数・TLS の設定・JWT である。書いたら `skills/crypto/scripts/crypto-check.sh` を回し、`RESULT: PASS` を確かめる。
   Python で書くときは、書く前に `skills/python/SKILL.md` を開いて従う。書いたら `bash skills/python/scripts/py-check.sh --base <ブランチ> <ディレクトリ>` を回し、RESULT と INFO の行を完了の報告に写す。
   FastAPI か Django で書くときは、`references/python-web.md` の 10 の決まりに従い、雛形 `templates/python-web/` を写す。書いたら `bash skills/backend/scripts/pyweb-check.sh --base <ブランチ> <ディレクトリ>` を回し、RESULT と INFO の行を完了の報告に写す。
   ASP.NET Core か EF Core で書くときは、`references/aspnet-core.md` と `references/ef-core.md` の決まりに従い、`templates/aspnet-core/` と `templates/ef-core/` の雛形から始める。C# は、書く前に `skills/csharp/SKILL.md` を開いて従い、書いたら `bash skills/csharp/scripts/csharp-check.sh --base <ブランチ> <ディレクトリ>` を回す。
   続けて `bash skills/backend/scripts/aspnet-check.sh --base <ブランチ> <ディレクトリ>` と、同じ引数で `bash skills/backend/scripts/efcore-check.sh` を回す。完了の報告には、検査ごとに RESULT の行と、[道具]・[人の確認]・[範囲] の INFO の行を貼る。[範囲] の行は、見なかったファイルがあるときだけ出る。
13. 契約を変えるときは、`scripts/contract-check.sh <旧版> <新版>` で壊す変更が 0 件であることを確かめる。.proto を変えるときは、`scripts/graphql-grpc-check.sh --base <ブランチ>` で分岐点の版と比べ、FAIL 0 を確かめる。buf が無い旨の INFO の行は、完了の報告に写す。
14. API や機能を消すとき、依存の大きな版を上げるときは、`templates/deprecation-plan.md` で廃止の計画を書く。消す前に呼び手を数え、知らせる・並べて動かす・消すの 3 段に日付を置く。契約の操作には "deprecated": true と、応答の Sunset と Deprecation の見出しを書く。終わりの印: `scripts/deprecation-check.sh <計画> <契約.json>` が FAIL 0。[契約] の WARN は直すか、理由を計画に書く。
15. 実装の終わりに、`bash skills/coding/scripts/code-check.sh --base main` と `bash skills/tdd/scripts/tdd-check.sh --base main --report <完了の報告>` を回す。終わりの印: 両方 PASS。最後の行を完了の報告に貼る。
16. 応答のヘッダー・Cookie・CORS・外の URL の取得・ファイルの受け取りを書いたら、`bash skills/security/scripts/web-hardening-check.sh --base main <ディレクトリ>` を回す。終わりの印: `RESULT: PASS web-hardening-check`。WARN は直すか、直さない理由を報告に書く。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 設計と実装計画 | `tmp/flow/<件名>/backend-plan.md` | 秘書（承認伺いに契約・段階・未確定の 3 点を写す） |
| 契約（OpenAPI 3.1 の JSON） | `tmp/flow/<件名>/openapi.json` | フロントエンド（エラー表、起点と `since` の使い方） |
| エラーの表と、画面仕様に無いコード | 計画のエラーの節 | デザイナー（文の決め） |
| 待ち受けの網、DB の利用者の権限、移行の時間帯、写しの消す日 | 計画の流出経路と移行の節 | インフラ |
| 要約のログの項目、p99 の予算、打ち切り | 計画の観測と性能予算の節 | SRE |
| 6 つの出口の守りと確認方法 | 計画の流出経路の節 | セキュリティ（審査の依頼） |
| データの辞書とクエリの記録（既存の DB を読んだとき） | キャッチアップでは地図のデータの節（tmp/catchup/ の下）。調査では記録を tmp/flow/<件名>/ に置く | 調査する役割と、計画を書くときの自分 |

秘書には、要約 10 行以内・未解決の対立・承認が要る判断の 3 つを `skills/secretary/templates/reply-from-role.md` の型で返す。承認が要るのは、契約を壊す変更、移行の時間帯、予算の値である。

## 禁止

- 契約を決めずに実装を始める。版を分けずに契約を壊す。エラーの 4 点を欠く応答。
- 上限のない OFFSET の一覧。画面側だけの認可。他人の資源に 403 を返して存在を教える。
- 既定で許す認可（断る操作だけを並べる）。経路ごとに書き足した判定。記録の無い認可の失敗。
- 冪等キーの無い書き込み。どこまで書けたか分からない部分成功の一括更新。
- 1 件ずつの問い合わせ。打ち切りの無い外部呼び出し。トランザクションの中の外部呼び出し。
- DB とキューへの二重の書き込み。DLQ の無いキュー。キャッシュを書き換える消し方。利用者で変わる応答を共有のキャッシュに置く。
- テナントを利用者の入力から取る。RLS の無いテナントの表。目的と保持の期間の無い個人情報の欄。
- UTC 以外での保存。小数の金額。足すことと消すことを同じリリースに入れる移行。
- 測定点の無い性能目標。測っていない数値を実測と書く。氏名・住所・検索の語・鍵をログに書く。
- 本物の鍵をファイルに書く。他の役割の判断を代行する。承認のない commit・push・Issue と PR の作成、本番への操作、データの削除と移行の実行。
- 辞書に無い列と値で数える。コードから読んだだけの数を、実測と書く。クエリの記録を手で書く。
- 書き込みの文を DB に流す。AI が本番の DB につなぐ。本番の行を写す。個人が分かる値を辞書と記録に残す。
- async def の中の止まる呼び出し。`*` と資格情報を組んだ CORS。DEBUG = True のまま配る設定。直書きの秘密と、組み立てた SQL を raw・execute に渡すこと。
- .proto のフィールドを reserved に入れずに消す、番号か型を変える。本番で GraphQL の introspection を開いたままにする。深さと重さの上限の無い GraphQL のサーバー。
- 呼び手を数えずに、API や機能を消す。消す日と移行の手引きを知らせずに消す。依存の大きな版上げを 2 つ、同じ PR に入れる。
- 既定で開いた ASP.NET Core の認可。`AllowAnyOrigin` と `AllowCredentials` の組。条件なしの開発者向けの例外ページ。`FromSqlRaw` に組み立てた SQL を渡すこと。改名を DropColumn と AddColumn で書いたマイグレーション。

## 提出前の確認

1. `scripts/contract-check.sh <契約.json>` が PASS。変えた契約は `<旧版> <新版>` の比較も PASS。
2. `scripts/backend-plan-check.sh <計画>` と `tools/check-file.sh <計画>` が PASS。
3. `scripts/query-count-check.sh --plan <計画> --app <実装>` が PASS（SQL の数が件数で増えない、p99 が予算内）。出力の MEASURE の行を計画に写した。
4. 流出経路の表の 6 行に、守りと確認方法がある。確認方法の試験が実在して通る。
5. 秘書に返す 3 つ（要約・未解決の対立・承認が要る判断）が `skills/secretary/scripts/reply-check.sh` を通る。
6. 既存の DB を読んだときは、`scripts/data-dictionary-check.sh <辞書> [<調査の文書>]` が PASS（数字の出どころ、条件の値、裏づけ、検算、読み取りだけ）。
7. 表と SQL を書いたときは、`scripts/schema-check.sh <DDL>` と `scripts/sql-check.sh <SQL・移行・実装>` が PASS。性能の主張には `scripts/explain-check.sh <EXPLAIN の出力>` の出力がある（WARN は理由を計画に書く）。
8. キューかキャッシュを使うときは、`scripts/async-check.sh <計画>` と `scripts/cache-check.sh <計画> --contract <契約>` が PASS。
9. 個人情報を持つときは `scripts/data-inventory-check.sh <一覧>` が PASS。テナントの表があるときは、`scripts/schema-check.sh` の RLS の決まりも PASS。
10. 実装したときは、`skills/coding/scripts/code-check.sh --base main` と `skills/tdd/scripts/tdd-check.sh --base main --report <完了の報告>` が PASS。
11. FastAPI か Django で書いたときは、`scripts/pyweb-check.sh --base <ブランチ> <ディレクトリ>` が PASS。WARN（`*` だけの CORS、os.environ の直の読み、str の秘密の欄、csrf_exempt、extra()）は直すか、理由を報告に書く。
12. Cookie・CORS・応答のヘッダー・外の URL の取得・ファイルの受け取りを書いたときは、`skills/security/scripts/web-hardening-check.sh --base main <ディレクトリ>` が PASS。
13. gRPC か GraphQL を書いたときは、`scripts/graphql-grpc-check.sh --base <ブランチ> <ディレクトリ>` が PASS。WARN（package の版、一覧の上限、batching の既定）は直すか、理由を計画に書く。
14. 廃止か依存の大きな版上げがあるときは、`scripts/deprecation-check.sh <計画> [<契約.json>]` が PASS。
15. ASP.NET Core で書いたときは、`scripts/aspnet-check.sh --base <ブランチ> <ディレクトリ>` が PASS。直すか注釈を書くのは、WARN の 4 つ（設定の検証・公開の口・HttpClient の再試行・ログの個人情報）である。注釈は `aspnet-check-ok:` に理由を書き、同じ理由を報告にも写す。
16. EF Core で書いたときは、`scripts/efcore-check.sh --base <ブランチ> <ディレクトリ>` が PASS。WARN の候補（分割・繰り返しの保存・一括の更新・順序）は 1 件ずつ確かめる。直さない物は `efcore-check-ok:` の注釈に理由を書き、同じ理由を報告にも写す。
