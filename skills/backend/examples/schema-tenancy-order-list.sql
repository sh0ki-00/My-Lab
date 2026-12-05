-- 完成例: 複数の店で使う注文の表（架空の題材。基準は PostgreSQL 16）。
-- テナント（契約した店）ごとに行を分け、RLS（行ごとに読める範囲を絞る決まり）で漏れを止める。
-- schema-check.sh が通る形の見本。決まりは references/privacy-and-tenancy.md の「マルチテナント」にある。
-- テナントの ID は、API が確かめたトークンから取り、要求ごとに set local app.tenant_id で渡す。利用者の入力からは取らない。
-- アプリの役割: app_user

create table tenants (
  id bigint generated always as identity primary key,
  -- 契約した店の名前は業務の一意のキー
  name text not null unique check (char_length(name) <= 100),
  created_at timestamptz not null default now()
);

create table customers (
  id bigint generated always as identity primary key,
  tenant_id bigint not null references tenants (id) on delete restrict,
  email text not null check (char_length(email) <= 254),
  created_at timestamptz not null default now(),
  -- メールの重なりはテナントの中だけで断る。別の店に同じ人がいてよい
  unique (tenant_id, email)
);

create table orders (
  -- 注文 ID はアプリが UUIDv7（時刻の順の ID）で作る
  id uuid primary key,
  tenant_id bigint not null references tenants (id) on delete restrict,
  customer_id bigint not null references customers (id) on delete restrict,
  order_no text not null check (char_length(order_no) <= 20),
  ship_date date not null,
  total_yen bigint not null check (total_yen >= 0),
  created_at timestamptz not null default now(),
  unique (tenant_id, order_no)
);

-- 一覧は「テナント・出荷の日・ID」の順に読む（keyset のページング）
create index orders_tenant_id_ship_date_id_idx on orders (tenant_id, ship_date, id);
create index orders_customer_id_idx on orders (customer_id);

-- 表の所有者は移行の役割 migrator。アプリの役割は所有者にも superuser にもせず、BYPASSRLS も付けない
create role app_user login nosuperuser nobypassrls;

-- ENABLE で RLS を有効にし、FORCE で所有者にも効かせる
alter table customers enable row level security;
alter table customers force row level security;
alter table orders enable row level security;
alter table orders force row level security;

-- USING は読む行、WITH CHECK は書く行を絞る。どちらも同じテナントの行だけ
create policy customers_tenant on customers for all to app_user
  using (tenant_id = current_setting('app.tenant_id')::bigint)
  with check (tenant_id = current_setting('app.tenant_id')::bigint);

create policy orders_tenant on orders for all to app_user
  using (tenant_id = current_setting('app.tenant_id')::bigint)
  with check (tenant_id = current_setting('app.tenant_id')::bigint);
