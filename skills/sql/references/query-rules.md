# SQL の書き方の決まり: 問い合わせの 6 つと表の設計の 3 つ

> **3 行でわかる要約**
> 1. 問い合わせ（SELECT などの読み書きの文）と表の設計の決まりを、悪い形と直した形の組で並べた資料です。基準は PostgreSQL です。
> 2. 決まりの持ち主は backend の検査（`db_check.py`）で、この資料は書き方と例を受け持ちます。
> 3. 9 つのうち 7 つは FAIL、ウィンドウ関数と CASE 式の 2 つは WARN です。WARN にした理由は 3 節にあります。

## 1. 問い合わせの決まり

問い合わせの決まりは 6 つで、`skills/backend/scripts/sql-check.sh` が .sql のファイルを読んで確かめます。角括弧は検査の出力に出る決まりの名前です。

| 決まり | 検査の出力 | 重さ | 出どころ |
|---|---|---|---|
| NULL との比較に = と <> を使わない。IS NULL、IS NOT NULL、IS DISTINCT FROM を使う | `[NULL の比較]` | FAIL | ミック『達人に学ぶ SQL 徹底指南書』4 章、Karwin『SQL アンチパターン』「Fear of the Unknown」 |
| GROUP BY に無い列を、集約せずに SELECT しない | `[GROUP BY の列]` | FAIL | Karwin「Ambiguous Groups」 |
| ORDER BY RANDOM() で 1 行を選ばない | `[乱数の並び]` | FAIL | Karwin「Random Selection」 |
| INSERT には列名を書く | `[INSERT の列名]` | FAIL | Karwin「Implicit Columns」 |
| 累計・順位・前の行との差は、自己結合や相関副問い合わせでなくウィンドウ関数で書く | `[ウィンドウ関数]` | WARN | ミック『達人に学ぶ SQL 徹底指南書』2 章 |
| 同じ表を条件だけ変えて UNION で何度も読まず、CASE 式で 1 回にまとめる | `[CASE 式]` | WARN | ミック『達人に学ぶ SQL 徹底指南書』1 章 |

直す前と直したあとの形は、次の表のとおりです。どれも PostgreSQL 16 の文で、表の名前は架空です。

| 決まり | 直す前 | 直したあと |
|---|---|---|
| NULL の比較 | `where assigned_to = null` | `where assigned_to is null` |
| NULL の比較（違う値だけ） | `where name <> $1`（NULL の行が消える） | `where name is distinct from $1` |
| GROUP BY の列 | `select product_id, count(*), bug_id from bugs group by product_id` | `row_number() over (partition by product_id order by reported desc, bug_id)` で 1 行を選ぶ |
| 乱数の並び | `order by random() limit 1` | `where id >= $1 order by id limit 1`（$1 はアプリが選んだ乱数）か `tablesample system (1)` |
| INSERT の列名 | `insert into accounts values (2, '鈴木')` | `insert into accounts (account_id, name) values (2, '鈴木')` |
| ウィンドウ関数 | `(select sum(b.amount) from daily b where b.day <= a.day)` | `sum(amount) over (order by day)` |
| CASE 式 | `select … from sales where status = 'paid' union all select … from sales where status = 'refunded'` | `sum(case when status = 'paid' then 1 else 0 end)` を 1 本の SELECT に並べる |

鍵の範囲に乱数を当てる形は、id の欠番が多いと選ばれる行が偏ります。偏りが困るなら、件数を数えてから選ぶ形にし、理由を注釈に書きます。OFFSET を使う形は、今の検査の `[OFFSET]` で落ちるので使いません。

## 2. 表の設計の決まり

表の設計の決まりは 3 つで、`skills/backend/scripts/schema-check.sh` が表を作る文（DDL）を読んで確かめます。どれも FAIL です。

| 決まり | 検査の出力 | 許す注釈 | 出どころ |
|---|---|---|---|
| 同じ形の表を年や月で分けない（sales_2024 など）。大きければ宣言のパーティション（1 つの表を DB の中で区切る仕組み）にする | `[年ごとの表]` | なし。PARTITION OF の子の表は鳴らない | Karwin「Metadata Tribbles」、ミック『達人に学ぶ DB 設計徹底指南書』7 章 |
| 番号つきの列（tag1、tag2、tag3）を並べない。1 行 1 値の子の表にする | `[番号つきの列]` | `-- 番号つきの列の理由: …` | Karwin「Multicolumn Attributes」 |
| 代わりの鍵（id）だけで、業務の一意のキーが無い表を作らない | `[業務のキー]` | `-- 業務のキーが無い理由: …` | Karwin「ID Required」、ミック『達人に学ぶ DB 設計徹底指南書』8 章 |

番号つきの列は、番号が 1 ずつ続く 2 列以上で鳴ります。ipv4 と ipv6 のような飛んだ番号は鳴りません。住所の 1 行目と 2 行目のように、列ごとに意味が違うときは注釈で理由を書きます。

代わりの鍵とは、業務の意味を持たない番号の主キーです。名前が id の主キーか、identity の主キーを代わりの鍵と見ます。業務の一意のキーは、UNIQUE の制約か一意のインデックスのどちらでも構いません。

木構造のデータ（親の ID だけを持つ表）は、検査では落としません。閉包テーブル（先祖と子孫の組を全部持つ表）にするかは設計の判断なので、深さの読み方を `query-patterns.md` の 5 節に置きます。

## 3. WARN にした 2 つの理由と、誤って鳴らない形

ウィンドウ関数と CASE 式の 2 つは、書いた形だけでは意図を決められないので WARN にしました。どちらも、同じ形で正しい問い合わせがあります。

| 決まり | 機械が見る形 | WARN にした理由 |
|---|---|---|
| ウィンドウ関数 | 同じ表を 2 つの別名で読み、別名どうしの同じ列を不等号で比べ、集約する文。OVER が既にあれば見ない | 期間が重なる予約を探す結合のように、不等号の自己結合が正しい場面がある |
| CASE 式 | UNION でつないだ SELECT のうち 2 つ以上が、同じ 1 つの表を結合なしで、条件だけ変えて読む文。再帰の WITH は見ない | 列の形が違う行を積む報告のように、UNION のほうが読みやすい場面がある |

WARN が出たら、ウィンドウ関数か CASE 式で書けるかを先に試します。書けない理由があれば、文の上の注釈に理由を 1 行書きます。

ほかの 7 つは、誤って鳴らないように、次の形を見ないことにしました。自己試験（`db_check.py sql --selftest` と `schema --selftest`）に、どの形も入れてあります。

| 見ない形 | 理由 |
|---|---|
| 文字列（'…'）と注釈（-- と /* */）の中の語 | 文の中身でなく、値と説明だから |
| UPDATE の SET の `= null` | 比べているのでなく、値を入れている |
| 列名を書いた INSERT と、`insert into 表 default values` | 列の並びに頼っていない |
| GROUP BY の式の列と番号（`group by 1`）、主キー（id）で束ねた表の列 | 式は読み違えやすいので鳴らさない側に倒す。主キーで束ねた列は値が決まる（PostgreSQL も通す） |
| PARTITION OF の子の表 | 宣言のパーティションの区画で、直した形そのもの |

## 4. 今の検査にある決まり

次の決まりは sql のスキルより前から backend の検査にあるので、この資料では足していません。決まりの表は `skills/backend/references/schema-and-sql.md` にあります。

| 検査 | 前からある決まり |
|---|---|
| `sql-check` | NOT IN の副問い合わせ / OFFSET / SELECT *（WARN） / 文字列で組み立てた SQL / 先頭が % の LIKE / 時刻の BETWEEN / 移行の決まり |
| `schema-check` | 時刻の型 / 金額の型 / serial の鍵 / 外部キーのインデックスと ON DELETE / 区切りの値 / 多態の参照 / 論理削除 |

## 出典

本の要点は、各書の要点のノートで読みました。参照日はすべて 2026-12-04 です。

| 出典 | 使った所 |
|---|---|
| ミック『達人に学ぶ SQL 徹底指南書 第 2 版』（翔泳社） | 三値論理、ウィンドウ関数、CASE 式 |
| ビル・カーウィン『SQL アンチパターン』（オライリー・ジャパン） | NULL の比較、GROUP BY の列、乱数の並び、INSERT の列名、年ごとの表、番号つきの列、業務のキー |
| ミック『達人に学ぶ DB 設計徹底指南書 第 2 版』（翔泳社） | テーブル分割、代理キーと一意の制約 |
| [PostgreSQL: Table Partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html) | 宣言のパーティション |
