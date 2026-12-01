# DB の設計と SQL の決まり: 型・鍵・制約・問い合わせ・移行・実行計画

> **3 行でわかる要約**
> 1. 表の設計と SQL を、海外の DB のプロが読んで直さずに通せる形にする決まりです。基準は PostgreSQL です。
> 2. 決まりの多くは、PostgreSQL の公式の文書と wiki から取りました。ほかに Use The Index, Luke!、strong_migrations、OWASP も使いました。
> 3. 検査は `scripts/schema-check.sh`・`scripts/sql-check.sh`・`scripts/explain-check.sh` で、MySQL との差は 4 節にあります。

## 1. スキーマの決まり

表を作る文（DDL）は、次の型と制約にそろえます。どれも `schema-check.sh` が DDL を読んで確かめます。

| 決まり | 理由 | 出どころ |
|---|---|---|
| 時刻の列は timestamptz | 時差なしの timestamp は、どの時刻帯の値か分からない | PostgreSQL wiki「Don't Do This」 |
| 金額は最小の単位の整数（円なら bigint）。小数が要るときだけ numeric と通貨の列。money・float・real を使わない | 浮動小数は丸めで金額がずれる | 同上。整数は backend の今の決まり |
| 鍵は generated always as identity。serial を使わない | identity は権限と順番の扱いが素直 | 同上 |
| UUID の鍵は UUIDv7（時刻の順）。gen_random_uuid() の v4 を鍵にしない | 時刻の順の鍵は、インデックスの局所性がよい | RFC 9562 |
| 外部キーの参照する側の列に、先頭がそろうインデックスを置く | 外部キーは自動でインデックスを作らない。無いと、親を消すたびに子の表を全部読む | PostgreSQL の制約の文書 |
| 外部キーには ON DELETE を書く（部品は CASCADE、独立した物は RESTRICT、任意の結びは SET NULL） | 関係ごとに、消したときの動きが違う | 同上 |
| 名前は小文字の snake_case で、引用符を使わない | 引用符つきの名前は、毎回引用符が要る | PostgreSQL wiki |
| 1 つの列に区切りの値を詰めない。外部キーの無い「型と ID」の多態の参照を置かない | 整合を DB が守れない | Karwin『SQL Antipatterns』（要約で読んだ） |
| 属性と値の汎用の表は、使うなら理由を書く | 型と制約を DB が守れない | 同上 |
| 論理削除（deleted_at）は、理由と、絞り込み・外部キー・消し込みの計画を書く | どの問い合わせにも絞り込みが要り、外部キーが消した行を守らない | Brandur「Soft deletion probably isn't worth it」 |
| varchar(n) と char(n) より text と CHECK | 長さの上限を変えるのに表を書き直さずに済む（WARN） | PostgreSQL wiki |
| 第 3 正規形より崩すときは、受け入れる異常を設計書に書く | 崩す理由を、後から読める | CMU 15-445 の正規形の講義の資料（要約で読んだ） |

## 2. 問い合わせと移行の決まり

問い合わせと移行の文は、次の形にそろえます。`sql-check.sh` が .sql と実装のファイルを読んで確かめます。

| 決まり | 理由 | 出どころ |
|---|---|---|
| 値は全部、束縛の引数で渡す。表と列の名前と並びの向きは、許す一覧から選ぶ | 文字列で組み立てると、注入の穴になる | OWASP の SQL インジェクションの対策の表 |
| 一覧は keyset のページング。並びに主キーを足して決まった順にし、並びと合うインデックスを置く。OFFSET を使わない | OFFSET は読み飛ばす行を全部読み、行が増えるとページがずれる | Use The Index, Luke!（Winand） |
| 先頭が % の LIKE を使わない。全文検索にする | 先頭の % はインデックスを使えない | 同上 |
| NOT IN の副問い合わせでなく NOT EXISTS | NULL が 1 つあると、NOT IN は何も返さない | PostgreSQL wiki |
| 時刻の範囲は BETWEEN でなく、>= と < の半開区間 | BETWEEN は両端を含み、境目の行が 2 回数えられる | 同上 |
| 移行は lock_timeout を置く（目安 10 秒） | ロックの待ちが、ほかの問い合わせを全部止める | strong_migrations、PostgreSQL の文書 |
| 既存の表のインデックスは CONCURRENTLY で、トランザクションの外で作る。失敗して残った INVALID のインデックスは消して作り直す | 普通の CREATE INDEX は、作るあいだ書き込みを止める | PostgreSQL の CREATE INDEX の文書 |
| 既存の表に足す外部キーと CHECK は NOT VALID で足し、別の段で VALIDATE する | 足す時に全部の行を読むロックを避ける | strong_migrations |
| 列の型と名前は変えず、足す・移す・消すの 3 段にする | 古い実装が読めなくなる。型の変更は表を書き直す | strong_migrations、Fowler の Parallel Change、Stripe の Online migrations |
| 既定値の無い NOT NULL の列を、既存の表に一度に足さない | 既存の行で落ちる | strong_migrations |

## 3. トランザクション・時間の上限・接続の数

トランザクションの分離レベルと時間の上限は、計画書の観測と性能予算の節に書きます。機械で見るのは、Repeatable Read と Serializable の再試行だけです。

| 決まり | 出どころ |
|---|---|
| トランザクションごとに分離レベルを書く。PostgreSQL の既定は Read Committed | PostgreSQL の分離レベルの文書 |
| Repeatable Read と Serializable では、40001 のエラーでトランザクションごと再試行する | 同上 |
| Read Committed では、更新の取りこぼし（後の書き込みが前を消す）が起きうる。同じ行を数えて書くなら、版番号か Serializable にする | Kleppmann の Hermitage |
| アプリの statement_timeout は役割かセッションで決め、設定ファイル全体には置かない | PostgreSQL の設定の文書 |
| 接続の数は「CPU の数×2＋ディスクの数」から始め、負荷の試験で決める | HikariCP「About Pool Sizing」 |
| 性能の主張には、EXPLAIN (ANALYZE, BUFFERS) の出力を添える。書き換える文は BEGIN と ROLLBACK で包む。見積もりの行と実際の行を比べる | PostgreSQL の EXPLAIN の文書 |

`explain-check.sh` は、見積もりと実際の行の差が 10 倍を超えた節と、10,000 行以上の全件読みを WARN で知らせます。どちらの線も社内の決めです。

## 4. MySQL との差

基準は PostgreSQL で、MySQL を使うプロジェクトでは次の差を読み替えます。読み替えの判断は、設計書の ADR に残します。

| 項目 | PostgreSQL | MySQL での読み替え | 出どころ |
|---|---|---|---|
| 時刻の型 | timestamptz | timestamptz は無い。UTC で保存し、型と時刻帯の決まりを ADR に書く | 一般の知識（MySQL の型の文書で確かめる） |
| 鍵 | identity | AUTO_INCREMENT | 同上 |
| 止めずにインデックスを作る | CONCURRENTLY | オンラインの DDL か、gh-ost（影の表に写して切り替える道具） | gh-ost の文書 |
| keyset の行の値 | `(a, b) > ($1, $2)` が使える | 行の値をインデックスの条件に使えない。`a > ? or (a = ? and b > ?)` に開く | Use The Index, Luke! |
| 既定の分離レベル | Read Committed | InnoDB は Repeatable Read。同じ名前でも、防ぐ異常が DB ごとに違う | PostgreSQL の文書、Hermitage |

## 出典

参照日はすべて 2026-12-01 です。

| 出典 | 使った所 |
|---|---|
| [PostgreSQL wiki: Don't Do This](https://wiki.postgresql.org/wiki/Don%27t_Do_This) | 型、名前、NOT IN、BETWEEN |
| [PostgreSQL: Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) | 外部キーのインデックス、ON DELETE |
| [PostgreSQL: CREATE INDEX](https://www.postgresql.org/docs/current/sql-createindex.html) | CONCURRENTLY、INVALID |
| [PostgreSQL: Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html) | 分離レベル、40001 |
| [PostgreSQL: Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html) | 実行計画 |
| [PostgreSQL: Client Connection Defaults](https://www.postgresql.org/docs/current/runtime-config-client.html) | 時間の上限 |
| [Use The Index, Luke!（Markus Winand）](https://use-the-index-luke.com/no-offset) | keyset、複数列のインデックス、LIKE |
| [strong_migrations](https://github.com/ankane/strong_migrations) | 移行の危ない操作と安全な道 |
| [Online migrations at scale（Stripe）](https://stripe.com/blog/online-migrations)、[Parallel Change（Fowler）](https://martinfowler.com/bliki/ParallelChange.html) | 足す・移す・消す |
| [OWASP SQL Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html) | 束縛の引数、許す一覧 |
| [Hermitage（Kleppmann）](https://github.com/ept/hermitage) | 分離レベルの差 |
| [RFC 9562](https://www.rfc-editor.org/rfc/rfc9562.html) | UUIDv7 |
| [About Pool Sizing（HikariCP）](https://github.com/brettwooldridge/HikariCP/wiki/About-Pool-Sizing) | 接続の数 |
| [gh-ost（GitHub）](https://github.com/github/gh-ost) | MySQL の止めない移行 |
| [Soft deletion probably isn't worth it（Brandur）](https://brandur.org/soft-deletion) | 論理削除 |
| [CMU 15-445/645](https://15445.courses.cs.cmu.edu/fall2025/) | 正規形（要約で読んだ） |
| SQL Antipatterns（Bill Karwin） | 区切りの値、多態の参照、属性と値（要約で読んだ） |
