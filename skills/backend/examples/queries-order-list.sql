-- 完成例: 注文の一覧の問い合わせ（架空の題材。基準は PostgreSQL 16）。
-- sql-check.sh が通る形の見本。値は全部 $1 から始まる束縛の引数で渡す。

-- 1. その日の出荷の対象の一覧。keyset のページング（直前に読んだ最後の出荷の日と ID から続きを読む）
--    $1 = 出荷の日の始まり、$2 = 次の日の始まり（半開区間）、$3 = ページの大きさ、$4 = 店、$6 と $7 = 直前の最後の行
select o.id, o.order_no, o.ship_date, o.total_yen
from orders o
where o.shop_id = $4
  and o.ship_date >= $1 and o.ship_date < $2
  and (o.ship_date, o.id) > ($6, $7)
  and not exists (
    select 1 from order_items i where i.order_id = o.id and i.quantity = 0
  )
order by o.ship_date, o.id
limit $3;

-- 2. 注文番号で 1 件を引く（店の中で一意）
select o.id, o.order_no, o.ship_date, o.total_yen
from orders o
where o.shop_id = $4
  and o.order_no = $5;

-- 3. 出荷の印を付ける。同じ注文に 2 人が同時に印を付けても、1 回だけにする
-- 再試行: Serializable で 40001（serialization_failure）が返ったら、トランザクションごと最大 3 回やり直す
begin;
set transaction isolation level serializable;
update orders set shipped_at = now()
where id = $1 and shop_id = $4 and shipped_at is null;
commit;
