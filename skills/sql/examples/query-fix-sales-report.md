# SQL の直しの記録: 店の売上の集計

> **3 行でわかる要約**
> 1. 店の売上の集計の SQL（架空の題材）を、sql のスキルの決まりで直した記録の完成例です。
> 2. 直す前は FAIL が 7 件と WARN が 2 件で、問い合わせの 6 つと表の 3 つの決まりに 1 件ずつ当たりました。
> 3. 直したあとは、`examples/schema-sales.sql` と `examples/queries-sales-report.sql` が FAIL 0、WARN 0 で通ります。

## 1. 直す前の検査の出力

直す前の SQL は `evals/fixtures/bad-queries.sql` と `evals/fixtures/bad-schema.sql` です。`scripts/sql-files-check.sh` に 2 本を渡すと、表の文は schema-check、問い合わせは sql-check に回ります。出力は次のとおりで、直し方の文は途中で切りました。

```text
FAIL bad-queries.sql:5 [NULL の比較] NULL との = と <> は真にも偽にもならず、行が黙って消える。…
FAIL bad-queries.sql:8 [GROUP BY の列] 列 s.receipt_no を GROUP BY に入れず、集約もせずに SELECT している。…
FAIL bad-queries.sql:11 [乱数の並び] ORDER BY RANDOM() は全部の行に乱数を振って並べ替える。…
FAIL bad-queries.sql:14 [INSERT の列名] 列名の無い INSERT は、列を足すか並べ替えると壊れる。…
WARN bad-queries.sql:17 [ウィンドウ関数] 同じ表を 2 つの別名で読み、不等号で比べて集約している。…
WARN bad-queries.sql:23 [CASE 式] 表 sales を UNION でつないだ SELECT ごとに条件だけ変えて読んでいる。…
RESULT: FAIL sql-check bad-queries.sql (FAIL 4、WARN 2)
FAIL bad-schema.sql:4 [年ごとの表] 表 sales_2025 は年か月で分けた表。…
FAIL bad-schema.sql:12 [番号つきの列] products の tag1、tag2、tag3 は同じ意味の値を列に並べている。…
FAIL bad-schema.sql:10 [業務のキー] products の鍵は代わりの鍵 id だけで、業務の一意のキーが無い。…
RESULT: FAIL schema-check bad-schema.sql (FAIL 3、WARN 0)
RESULT: FAIL sql-files-check (2 本、FAIL のファイル 2)
```

## 2. 直した所

出力の 1 行ごとに、直した形を `references/query-patterns.md` の型から選びました。表の番号は、直したあとの文の番号です。

| 決まり | 直す前 | 直したあと | 直した先 |
|---|---|---|---|
| NULL の比較 | `where c.parent_id = null` | `where c.parent_id is null` | 問い合わせの 5 |
| GROUP BY の列 | `max(amount_yen)` と素の `receipt_no` を並べた | `row_number()` で店ごとに 1 行を選ぶ | 問い合わせの 2 |
| 乱数の並び | `order by random() limit 1` | `where p.id >= $1 order by p.id limit 1` | 問い合わせの 7 |
| INSERT の列名 | `insert into product_tags values ($1, $2)` | `insert into product_tags (product_id, tag) …` と `on conflict` | 問い合わせの 8 |
| ウィンドウ関数 | 累計を相関副問い合わせで作った | `sum(sum(amount_yen)) over (partition by shop_id order by …)` | 問い合わせの 1 |
| CASE 式 | 同じ表を UNION ALL で 2 回読んだ | `sum(case when status = 'paid' then 1 else 0 end)` を並べる | 問い合わせの 3 |
| 年ごとの表 | `create table sales_2025 (…)` | `sales` を `partition by range (sold_on)` にし、年は `partition of` の区画にする | 表の sales |
| 番号つきの列 | `tag1`、`tag2`、`tag3` の列 | 子の表 `product_tags` と主キー `(product_id, tag)` | 表の product_tags |
| 業務のキー | `products` の鍵が id だけ | `sku` に UNIQUE を付ける | 表の products |

乱数の並びの直し方は、id の欠番が多いと選ばれる品目が偏ります。この題材では品目を消さないので偏りは小さいと見て、鍵の範囲に乱数を当てる形にしました。品目を消す運用に変わったら、件数から選ぶ形に戻します。

## 3. 直したあとの検査の出力

直したあとの 2 本を同じ道具に渡すと、どちらも FAIL 0、WARN 0 で通ります。出力は次のとおりです。

```text
RESULT: PASS schema-check skills/sql/examples/schema-sales.sql (FAIL 0、WARN 0)
RESULT: PASS sql-check skills/sql/examples/queries-sales-report.sql (FAIL 0、WARN 0)
RESULT: PASS sql-files-check (2 本、FAIL のファイル 0)
```

WARN の 2 つは、書き直せたので注釈は要りませんでした。書き直せない理由があるときは、文の上の注釈に理由を 1 行書きます。

## 4. 確かめていないこと

検査は文の形だけを読むので、確かめていないことが 2 つ残ります。

| 確かめていないこと | 確かめ方 |
|---|---|
| PostgreSQL 16 で文が通るか | 開発の DB で表を作り、問い合わせを流す |
| 問い合わせの速さ | 件数を入れた表で `EXPLAIN (ANALYZE, BUFFERS)` を取り、`skills/backend/scripts/explain-check.sh` に渡す |
