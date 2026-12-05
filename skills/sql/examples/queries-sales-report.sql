-- 完成例: 店の売上の集計の問い合わせ（架空の題材。基準は PostgreSQL 16）。
-- sql-check.sh が通る形の見本。表は schema-sales.sql。値は全部 $1 から始まる束縛の引数で渡す。
-- 期間は $1 = 始まり、$2 = 終わりの半開区間（>= と <）。型は references/query-patterns.md にある。

-- 1. 店ごとの月の売上と、月の累計（ウィンドウ関数。自己結合で累計を作らない）
select s.shop_id,
       date_trunc('month', s.sold_on)::date as sales_month,
       sum(s.amount_yen) as month_yen,
       sum(sum(s.amount_yen)) over (partition by s.shop_id order by date_trunc('month', s.sold_on)) as running_yen
from sales s
where s.sold_on >= $1 and s.sold_on < $2
  and s.status = 'paid'
group by s.shop_id, date_trunc('month', s.sold_on)
order by s.shop_id, sales_month;

-- 2. 店ごとに、金額が最も大きい売上を 1 件（GROUP BY に無い列を素で選ばず、ROW_NUMBER で 1 行を選ぶ）
select r.shop_id, r.receipt_no, r.amount_yen
from (
  select s.shop_id, s.receipt_no, s.amount_yen,
         row_number() over (partition by s.shop_id order by s.amount_yen desc, s.receipt_no) as rn
  from sales s
  where s.sold_on >= $1 and s.sold_on < $2
) r
where r.rn = 1;

-- 3. 支払いと返金の件数を 1 回の読みで（同じ表を UNION で 2 回読まず、CASE 式で並べる）
select s.shop_id,
       sum(case when s.status = 'paid' then 1 else 0 end) as paid_count,
       sum(case when s.status = 'refunded' then 1 else 0 end) as refunded_count
from sales s
where s.sold_on >= $1 and s.sold_on < $2
group by s.shop_id;

-- 4. 指定のタグを全部持つ品目（関係の割り算）。$1 = タグの配列
select t.product_id
from product_tags t
where t.tag = any($1::text[])
group by t.product_id
having count(distinct t.tag) = cardinality($1::text[]);

-- 5. 分類の根（NULL は IS NULL で比べる。= null は 1 行も返さない）
select c.id, c.name
from categories c
where c.parent_id is null
order by c.name, c.id;

-- 6. 分類の木を深さつきで読む（再帰の WITH。循環に備えて深さの上限 20 を置く。上限は社内の決め）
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

-- 7. 品目を乱数で 1 件（ORDER BY RANDOM() で全件を並べ替えず、鍵の範囲に乱数を当てる）
--    $1 = アプリが 1 から最大の id までで選んだ乱数。欠番が多いと偏るので、偏りが困るときは件数から選ぶ
select p.id, p.sku, p.name
from products p
where p.id >= $1
order by p.id
limit 1;

-- 8. タグを足す（列名を書く。重なりは主キーで断り、2 回目は何もしない）
insert into product_tags (product_id, tag)
values ($1, $2)
on conflict (product_id, tag) do nothing;

-- 9. 名前が変わった品目だけを書き換える（<> でなく IS DISTINCT FROM。NULL からの変化も拾う）
update products
set name = $2
where id = $1
  and name is distinct from $2;
