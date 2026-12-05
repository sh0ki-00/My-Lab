# 問い合わせの型: 三値論理・ウィンドウ関数・CASE 式・関係の割り算・木構造

> **3 行でわかる要約**
> 1. SQL を手順でなく集合で書くための 5 つの型を、悪い形と直した形の組で並べた資料です。基準は PostgreSQL 16 です。
> 2. 型は、ミック『達人に学ぶ SQL 徹底指南書』と Karwin『SQL アンチパターン』の要点から選びました。
> 3. どの型の直した形も、`skills/backend/scripts/sql-check.sh` を通ります。通る完成例は `examples/queries-sales-report.sql` です。

## 1. 三値論理（真・偽・不明）

SQL の比較は、真と偽のほかに不明を返し、WHERE は真の行だけを残します。NULL との比較は不明になるので、行が黙って消えます。

| 書き方 | 結果 | 直し方 |
|---|---|---|
| `x = null` | いつも不明。1 行も返らない | `x is null` |
| `x <> 7` | x が NULL の行は返らない | 7 以外と NULL の両方が要るなら `x is distinct from 7` |
| `x not in (select y …)` | y に NULL が 1 つあると 1 行も返らない | `not exists (select 1 … where y = x)` |
| `count(x)` と `count(*)` | 前者は NULL を数えない | 数えたい物に合わせて選び、注釈に書く |
| `avg(x)` | NULL の行を除いた平均 | 0 として数えるなら `avg(coalesce(x, 0))` と書き、理由を注釈に書く |

値が変わった行だけを書き換えるときは、IS DISTINCT FROM を使います。`<>` で書くと、NULL から値への変化を取りこぼします。

```sql
update products
set name = $2
where id = $1
  and name is distinct from $2;
```

## 2. ウィンドウ関数

ウィンドウ関数は、行を畳まずに、行の集まりの計算を行ごとに添えます。累計・順位・前の行との差を、自己結合なしの 1 回の読みで書けます。

| 求める物 | 書き方 |
|---|---|
| 累計 | `sum(amount) over (partition by shop_id order by sold_on, receipt_no)` |
| 移動平均（直近 3 行） | `avg(amount) over (order by day rows between 2 preceding and current row)` |
| 順位（同点は同じ順位で次を飛ばす） | `rank() over (partition by shop_id order by amount desc)` |
| 同点でも別の番号 | `row_number() over (order by amount desc, id)`（第 2 キーで順を決める） |
| 前の行との差 | `amount - lag(amount) over (partition by shop_id order by month)` |
| グループごとの上位 1 件 | 副問い合わせで `row_number()` を振り、外側で `where rn = 1` |

ウィンドウ関数は SELECT の位置で計算されるので、WHERE では絞れません。絞るときは副問い合わせか WITH で包みます。

```sql
select r.shop_id, r.receipt_no, r.amount_yen
from (
  select s.shop_id, s.receipt_no, s.amount_yen,
         row_number() over (partition by s.shop_id order by s.amount_yen desc, s.receipt_no) as rn
  from sales s
  where s.sold_on >= $1 and s.sold_on < $2
) r
where r.rn = 1;
```

累計を相関副問い合わせで書くと、行ごとに同じ表を読み直します。検査は `[ウィンドウ関数]` の WARN で知らせます。

## 3. CASE 式

CASE 式は、条件に応じて値を返す式です。値の書ける所ならどこにでも置けます。集約と組み合わせると、条件ごとの件数を 1 回の読みで横に並べられます。

| 使い方 | 書き方 | 気をつけること |
|---|---|---|
| 条件ごとの件数 | `sum(case when status = 'paid' then 1 else 0 end)` | ELSE を書き忘れると、当たらない行は NULL になる |
| 縦横の入れ替え | 年ごとに `sum(case when year = 2025 then amount else 0 end) as y2025` | 列の数は文に書くので、年が増えたら文を直す |
| 条件つきの更新 | `set salary = case when … then … else salary end` | 2 本の UPDATE に分けると、1 本目の結果が 2 本目の条件に効く |
| NULL の判定 | 検索 CASE の `case when x is null then …` | 単純 CASE の `case x when null` はいつも当たらない |

同じ表を条件だけ変えて UNION でつなぐと、表をつないだ数だけ読みます。検査は `[CASE 式]` の WARN で知らせます。

```sql
select s.shop_id,
       sum(case when s.status = 'paid' then 1 else 0 end) as paid_count,
       sum(case when s.status = 'refunded' then 1 else 0 end) as refunded_count
from sales s
where s.sold_on >= $1 and s.sold_on < $2
group by s.shop_id;
```

## 4. 関係の割り算（全部を持つ物を探す）

関係の割り算は、ある集合を全部含む物を探す操作です。例は「指定のタグを全部持つ品目」や「必須の研修を全部受けた人」です。書き方は 2 つあります。

| 書き方 | 向く場面 |
|---|---|
| 絞ってから数える: `where tag = any($1) group by product_id having count(distinct tag) = cardinality($1)` | 探す集合が引数で、件数が分かるとき |
| 2 重の NOT EXISTS:「持っていない物が 1 つも無い」 | 探す集合が別の表にあるとき |

```sql
select t.product_id
from product_tags t
where t.tag = any($1::text[])
group by t.product_id
having count(distinct t.tag) = cardinality($1::text[]);
```

2 重の NOT EXISTS は、次の形です。必須の研修の表 required_courses と、受けた記録の表 enrollments を例にします。

```sql
select e.id
from employees e
where not exists (
  select 1 from required_courses rc
  where not exists (
    select 1 from enrollments en
    where en.employee_id = e.id and en.course_id = rc.course_id
  )
);
```

## 5. 木構造のデータ（親の ID だけを持つ表）

親の ID だけを持つ表は、再帰の WITH で深さを問わずに読めます。閉包テーブルにするかは、読み書きの比と深さで決める設計の判断なので、検査では落としません。

```mermaid
flowchart TD
  Q["木をどう持つか"] --> R{"再帰の WITH を使えるか"}
  R -->|"使える"| A["親の ID のまま WITH RECURSIVE で読む"]
  R -->|"使えない"| S{"読みが書きより多いか"}
  S -->|"多い"| B["閉包テーブル"]
  S -->|"多くない"| C["経路の列（1/2/4/）"]
  A --> D{"性能が足りるか"}
  D -->|"足りない"| B
```

図の読み方: 上から読みます。PostgreSQL は再帰の WITH を使えるので、まず親の ID のまま読み、性能が足りなくなってから閉包テーブルへ移します。

| 気をつけること | 書き方 |
|---|---|
| 循環のあるデータで止まらない | 深さの上限を条件に入れる（`where t.depth < 20`）か、UNION ALL でなく UNION にする |
| 結果の順が決まらない | 外側に `order by depth, id` を書く |
| 親の列の外部キー | `references categories (id) on delete restrict` と、親の列が先頭のインデックスを置く |

```sql
with recursive tree as (
  select c.id, c.parent_id, c.name, 0 as depth
  from categories c
  where c.id = $1
  union all
  select c.id, c.parent_id, c.name, t.depth + 1
  from categories c
  join tree t on c.parent_id = t.id
  where t.depth < 20
)
select id, name, depth
from tree
order by depth, id;
```

深さの上限 20 は社内の決めです。業務の木の深さを数えてから、余裕を見て決めます。

## 出典

本の要点は、各書の要点のノートで読みました。参照日はすべて 2026-12-04 です。

| 出典 | 使った所 |
|---|---|
| ミック『達人に学ぶ SQL 徹底指南書 第 2 版』（翔泳社） | 1 章 CASE 式、2 章 ウィンドウ関数、4 章 三値論理、6 章 関係の割り算、20 章 2 重の NOT EXISTS、21 章 再帰 |
| ビル・カーウィン『SQL アンチパターン』（オライリー・ジャパン） | 「Naive Trees」の閉包テーブル、「Fear of the Unknown」 |
| [PostgreSQL: WITH Queries](https://www.postgresql.org/docs/current/queries-with.html) | 再帰の WITH |
| [PostgreSQL: Window Functions](https://www.postgresql.org/docs/current/tutorial-window.html) | ウィンドウ関数 |
