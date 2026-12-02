-- 負例: マルチテナントの決まりに外れた表（架空）。schema-check.sh がテナントの決まりの名前で落とす。
-- アプリの役割の注釈が無く、FORCE と WITH CHECK が無く、一意のキーに tenant_id が無く、役割に BYPASSRLS がある。

create table tenants (
  id bigint generated always as identity primary key,
  name text not null
);

create table orders (
  id uuid primary key,
  tenant_id bigint not null references tenants (id) on delete restrict,
  order_no text not null,
  unique (order_no)
);

create index orders_tenant_id_idx on orders (tenant_id);

create table customers (
  id bigint generated always as identity primary key,
  tenant_id bigint not null references tenants (id) on delete restrict
);

create index customers_tenant_id_idx on customers (tenant_id);

create role app_user login bypassrls;

alter table orders enable row level security;

create policy orders_tenant on orders for all to app_user
  using (tenant_id = current_setting('app.tenant_id')::bigint);
