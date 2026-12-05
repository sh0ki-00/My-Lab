-- 完成例: 注文の一覧の表（架空の題材。基準は PostgreSQL 16）。
-- schema-check.sh が通る形の見本。時刻は timestamptz、金額は円の整数、鍵は identity と UUIDv7、
-- 外部キーには先頭がそろうインデックスと ON DELETE を置き、代わりの鍵の表にも業務の一意のキーを置く。

create table shops (
  id bigint generated always as identity primary key,
  -- 店の名前は業務の一意のキー。代わりの鍵 id だけでは、同じ店が 2 行入る
  name text not null unique check (char_length(name) <= 100),
  created_at timestamptz not null default now()
);

create table orders (
  -- 注文 ID はアプリが UUIDv7（時刻の順の ID）で作る。決めた記録は ADR-0003
  id uuid primary key,
  shop_id bigint not null references shops (id) on delete restrict,
  order_no text not null check (char_length(order_no) <= 20),
  ship_date date not null,
  total_yen bigint not null check (total_yen >= 0),
  shipped_at timestamptz,
  created_at timestamptz not null default now(),
  unique (shop_id, order_no)
);

-- 一覧は「店・出荷の日・ID」の順に読む（keyset のページング）
create index orders_shop_id_ship_date_id_idx on orders (shop_id, ship_date, id);

create table order_items (
  id bigint generated always as identity primary key,
  order_id uuid not null references orders (id) on delete cascade,
  sku text not null check (char_length(sku) <= 40),
  quantity integer not null check (quantity > 0),
  unit_price_yen bigint not null check (unit_price_yen >= 0),
  -- 同じ注文に同じ SKU を 2 行入れない（業務の一意のキー）。先頭を sku にし、SKU から注文を引く読みにも使う
  unique (sku, order_id)
);

create index order_items_order_id_idx on order_items (order_id);
