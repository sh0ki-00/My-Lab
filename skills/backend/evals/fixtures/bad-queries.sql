-- 負例: sql-check.sh が 8 つの決まりで落とす問い合わせと移行（架空）。SELECT * は WARN。
select * from orders o
where o.created_at between $1 and $2
  and o.order_no like '%' || $3
  and o.id not in (select order_id from order_items)
order by o.created_at
limit 50 offset $4;

begin;
set transaction isolation level serializable;
update orders set shipped_at = now() where id = $1;
commit;

alter table orders add column note text not null;
create index orders_note_idx on orders (note);
