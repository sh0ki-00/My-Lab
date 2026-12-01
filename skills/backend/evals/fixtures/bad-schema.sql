-- 負例: schema-check.sh が 9 つの決まりで落とす表（架空）。
create table "Orders" (
  id bigserial primary key,
  shop_id bigint references shops (id),
  total_price double precision,
  tag_ids text,
  owner_type text,
  owner_id bigint,
  created_at timestamp,
  deleted_at timestamptz
);
