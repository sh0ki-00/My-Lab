# backend の試験ケース

`run.sh` が回す試験ケースは 10 件です。どれも機械で合否が決まり、1 件でも落ちたら提出しません。

| # | ケース | 与えるもの | 合格の条件 |
|---|---|---|---|
| 1 | 完成例と雛形 | 計画の完成例と雛形、契約の完成例と雛形 | 完成例は通り、計画の雛形は穴で落ちる。契約の 2 つは 1 版の決まりを通る |
| 2 | 計画の欠け | `fixtures/bad-plan.md` | 契約・認可・冪等・エラー・移行・問い合わせ・性能予算・信頼性・観測・流出経路・テスト・段階・必須の節の 13 で落ちる |
| 3 | 契約の欠けと壊す変更 | `fixtures/bad-contract.json`、壊した 2 版目 | 4 つの決まりと 6 種類の壊す変更で落ちる。同じ版どうしは通る |
| 4 | 問い合わせの数と p99 | 見本の API と、わざと N+1 にした写し | 見本は 24 件と 400 件で SQL の数が同じで、p99 が予算内。写しは N+1 で落ちる |
| 5 | 見本の API の振る舞い | `samples/api/test_orders_api.py` | 80 本の試験が全部通る（PostgreSQL の容器が無ければ、その 6 本は飛ばす。契約の形、認可、冪等、旧 API と新 API の 4 つの決まり、足し算の移行、since、HTTP の入口、エラー、ログ、DB の権限の一覧、注入） |
| 6 | 既存のデータを読む道具 | `fixtures/data/shop.sql` のサンプルの DB、辞書と調査の文書の正例、記録の負例 2 つ | 写し・集計・クエリ・書き込む処理が通り、正例は検査を通る。結論の数を変える、辞書に無い値で絞る、UPDATE の文を混ぜる、読み取り専用でない開き方などの負例は決まりの名前で落ちる。査読のあとに、別名の個人情報、\r の注釈、結論の数の 5 つの書き方、データの節の根拠、基準の数字などの負例を足した。テンプレートは穴で落ちる。辞書の完成例 `examples/data-dictionary-messy-shop.md` は `--root samples/messy-shop` で通る。git の無いプロジェクトの辞書は、commit の欄が「git なし」と作った時刻と根拠のハッシュ値なら通り、ハッシュ値が無いか、git の作業ツリーの中か、根拠のファイルが変わると [鮮度] で落ちる |
| 7 | DB の設計と SQL | `examples/schema-order-list.sql`、`queries-order-list.sql`、`migration-order-list.sql`、`explain-order-list.txt` と、`fixtures/bad-schema.sql`、`bad-queries.sql`、`bad-query-builder.py`、`bad-explain.txt` | 完成例 4 本が通る。壊したスキーマは 9 つ、問い合わせと移行は 8 つの決まりの名前で落ち、文字列で組み立てた SQL は [束縛] で落ちる。悪い実行計画は見積もりの差と全件読みを WARN で知らせる |
| 8 | Web API の 12 の決まり | `fixtures/bad-contract-web.json`、完成例の契約 | 負例の契約が、OpenAPI・パス・起点の送り・エラーの形・エラーのコード・冪等キー・長い処理・楽観ロック・PATCH・回数の上限・版・契約の試験の 12 の決まりの名前で落ちる。完成例の契約のエラーは application/problem+json |
| 9 | 非同期とキャッシュ | `examples/async-cache-order-list.md`、完成例の契約、`templates/async-cache.md`、`fixtures/bad-async-cache.md` | 完成例は async-check と cache-check（契約つき）を通る。雛形は穴埋めで落ちる。負例は、非同期の 11（届け方の保証・重複のキー・順番・outbox・DLQ・見えなくなる時間・同時の数・通知・DLQ の戻し方・saga・定期ジョブ）と、キャッシュの 7（期限と古さ・消し方・押し寄せ・共有のキャッシュ・検証子・CDN・CDN の消し方）の名前で落ちる |
| 10 | 個人情報とマルチテナント | `examples/data-inventory-order-list.md`、`examples/schema-tenancy-order-list.sql`、`templates/data-inventory.md`、`fixtures/bad-data-inventory.md`、`fixtures/bad-tenancy.sql` | 完成例は data-inventory-check と schema-check を通る。雛形は穴埋めで落ちる。個人情報の負例は 11（一覧・目的・保持・見られる役割・消す範囲・消える日数・知らせ・法の確かめ・外国・ログに書かない物・必ず書く出来事）、テナントの負例は 5（アプリの役割・RLS を越える役割・テナントの RLS・RLS の方針・テナントの一意）の名前で落ちる。tenant_id の無いスキーマには、テナントの決まりを当てない |
