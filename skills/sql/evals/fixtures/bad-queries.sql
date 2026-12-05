-- 負例: sql-check.sh が問い合わせの 6 つの決まりで落とすか知らせる問い合わせ（架空。表は examples/schema-sales.sql）。
-- FAIL は NULL の比較・GROUP BY の列・乱数の並び・INSERT の列名、WARN はウィンドウ関数・CASE 式。

-- NULL を = で比べている。1 行も返らない
select c.id, c.name from categories c where c.parent_id = null;

-- receipt_no を GROUP BY に入れず、集約もしていない。どの行の値か決まらない
select s.shop_id, max(s.amount_yen) as top_yen, s.receipt_no from sales s group by s.shop_id;

-- 全部の行に乱数を振って並べ替えている
select p.id, p.sku from products p order by random() limit 1;

-- 列名の無い INSERT。列を足すと壊れる
insert into product_tags values ($1, $2);

-- 累計を相関副問い合わせで作っている。行ごとに同じ表を読み直す
select a.shop_id, a.receipt_no,
       (select sum(b.amount_yen) from sales b where b.shop_id = a.shop_id and b.sold_on <= a.sold_on) as running_yen
from sales a
where a.shop_id = $1;

-- 同じ表を条件だけ変えて UNION で 2 回読んでいる
select 'paid' as kind, count(*) as n from sales where status = 'paid'
union all
select 'refunded' as kind, count(*) as n from sales where status = 'refunded';
