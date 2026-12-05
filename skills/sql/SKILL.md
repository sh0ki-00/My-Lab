---
name: sql
description: SQL の問い合わせと表を書くとき・直すときに、集合で考える書き方と型を引く。三値論理（NULL は IS NULL と IS DISTINCT FROM で比べる）、ウィンドウ関数（累計・順位・前の行との差）、CASE 式（同じ表を UNION で何度も読まない）、関係の割り算、木構造のデータの再帰の WITH の型と、通る完成例を持つ。決まりの持ち主は backend の検査で、このスキルは書き方と例を受け持つ。検査は新しく作らず、skills/backend/scripts/ の sql-check と schema-check を呼ぶ（scripts/sql-files-check.sh が .sql を振り分ける）。基準は PostgreSQL。Use when writing, fixing or reviewing SQL queries or table definitions, especially NULL comparisons, GROUP BY, window functions, CASE expressions, relational division, recursive CTEs for trees, random row selection, INSERT column lists, year-split tables, repeated numbered columns or surrogate-only keys. Triggers: SQL を書いて, SQL を直して, SQL, クエリ, ウィンドウ関数, 集計の SQL, 累計, 順位, CASE 式, 再帰 CTE, WITH RECURSIVE, 三値論理, NULL の比較, 関係の割り算, 木構造.
---

# sql — 集合で書き、backend の検査で落とさない SQL にする

## いつ使うか

SQL の問い合わせ（SELECT・INSERT・UPDATE・DELETE）を書くとき、直すとき、他人の SQL を読むときに使う。表を作る文（DDL）の設計の決まりも、例はここにある。

決まりの持ち主は backend の検査（`skills/backend/scripts/db_check.py` と `skills/backend/references/schema-and-sql.md`）である。このスキルは書き方と例を受け持ち、決まりを別に持たない。API の契約・移行の段取り・実行計画の読み方は `backend` のスキルで決める。

## 先に読むもの

- `references/query-rules.md`（問い合わせの 6 つと表の 3 つの決まり、直す前と直したあと、WARN にした理由、誤って鳴らない形）。
- `references/query-patterns.md`（三値論理、ウィンドウ関数、CASE 式、関係の割り算、木構造のデータの 5 つの型）。
- `skills/backend/references/schema-and-sql.md`（型・鍵・制約、keyset のページング、移行、分離レベル、MySQL との差）。
- `templates/query-template.sql`（問い合わせの .sql の雛形）。
- `examples/schema-sales.sql` と `examples/queries-sales-report.sql`（通る完成例）、`examples/query-fix-sales-report.md`（直す前の出力と直した所の記録）。

## 判断の観点

1. 手順でなく集合で書いたか。行ごとのループや、同じ表の読み直しを 1 本の文にまとめたか。
2. NULL の行がどこで消えるかを言えるか。= と <> と NOT IN を NULL に当てていないか。
3. 1 つの値が、どの行から来たか決まっているか。GROUP BY に無い列を素で選んでいないか。
4. 表と列の形が変わっても壊れないか。列名の無い INSERT と SELECT * を残していないか。
5. 件数が増えても速さが保てるか。全件の並べ替え（ORDER BY RANDOM()）と、行ごとの副問い合わせを避けたか。
6. 表の形がデータの意味に合うか。年や番号を表と列の名前に入れず、業務の一意のキーを DB に守らせたか。

## 手順

1. 何を返すかを 1 文で書き、読む表と引数を決める。`templates/query-template.sql` を写し、頭の注釈を埋める。終わりの印: 引数の意味と時刻の範囲の端が書けた。
2. 型を選ぶ。累計・順位・前の行との差はウィンドウ関数、条件ごとの件数は CASE 式、全部を持つ物は関係の割り算、木は再帰の WITH にする（`references/query-patterns.md`）。
3. 書く。値は束縛の引数で渡し、列は名指しし、NULL は IS NULL か IS DISTINCT FROM で比べる。一覧は keyset のページングにする（`skills/backend/references/schema-and-sql.md` の 2 節）。
4. 表を足すときは、年ごとの表・番号つきの列・業務のキーの無い表を作らない（`references/query-rules.md` の 2 節）。
5. 検査を通す。`bash skills/sql/scripts/sql-files-check.sh <.sql>...` が、表の文は `schema-check.sh`、問い合わせは `sql-check.sh` に回す。backend の検査を直接呼んでもよい。終わりの印: `RESULT: PASS`。
6. WARN が出たら、ウィンドウ関数か CASE 式で書けるかを先に試す。書けない理由があれば、文の上の注釈に理由を 1 行書く。
7. 性能の主張があるときは、件数を入れた表で `EXPLAIN (ANALYZE, BUFFERS)` を取り、`skills/backend/scripts/explain-check.sh` に渡す。
8. 直した記録が要るときは、`examples/query-fix-sales-report.md` の形で、直す前の出力・直した所・直したあとの出力・確かめていないことを書く。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 問い合わせと表の .sql | 依頼のリポジトリの決まった置き場。無ければ `tmp/flow/<件名>/` | 依頼した役割（多くは backend） |
| 直した記録（要るとき） | `tmp/flow/<件名>/sql-fix.md` | 取りまとめ役が検査し、依頼者に出す |
| 決まりを足す・変える提案 | 記録の未確定の節 | backend（決まりの持ち主） |

このスキルで決まりを足したくなったら、`db_check.py` と `skills/backend/references/schema-and-sql.md` に足す提案にする。同じ決まりを 2 か所に書かない。

## 禁止

- 決まりと検査を、このスキルの中に別に作ること。backend の検査を緩めること。
- NULL との = と <>。GROUP BY に無い素の列。ORDER BY RANDOM()。列名の無い INSERT。
- 文字列で組み立てた SQL。OFFSET の一覧。先頭が % の LIKE。時刻の BETWEEN。
- 年や月で分けた同じ形の表。番号つきの列。代わりの鍵だけで、業務で一意な列の組を持たない表。
- 実行していない検査を通したと書くこと。測っていない速さを書くこと。
- 本番の DB に AI がつなぐこと。書き込みの文を本番に流すこと。

## 提出前の確認

1. `bash skills/sql/scripts/sql-files-check.sh <.sql>...` が PASS（中で `sql-check.sh` と `schema-check.sh` が PASS）。
2. WARN が残っていれば、文の上の注釈に理由がある。
3. 引数の意味、時刻の範囲の端、分離レベルが、文の頭の注釈にある。
4. 直した記録を書いたときは、`bash tools/check-file.sh <記録>` が PASS。
