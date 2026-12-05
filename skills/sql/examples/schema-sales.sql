-- 完成例: 店の売上と品目の表（架空の題材。基準は PostgreSQL 16）。
-- schema-check.sh が通る形の見本。売上は年で表を分けず宣言のパーティションにし、タグは 1 行 1 タグの子の表にする。
-- 代わりの鍵（id）の表にも、業務の一意のキーを置く。決まりは skills/sql/references/query-rules.md の 2 節。

create table shops (
  id bigint generated always as identity primary key,
  -- 店の番号は業務の一意のキー。id だけでは同じ店が 2 行入る
  shop_code text not null unique check (char_length(shop_code) <= 20),
  name text not null check (char_length(name) <= 100)
);

-- 売上は sales_2025 のような年ごとの表にせず、売った日で区切る。主キーには区切りの列を含める
create table sales (
  shop_id bigint not null references shops (id) on delete restrict,
  receipt_no text not null check (char_length(receipt_no) <= 30),
  sold_on date not null,
  amount_yen bigint not null check (amount_yen >= 0),
  status text not null check (status in ('paid', 'refunded')),
  primary key (shop_id, receipt_no, sold_on)
) partition by range (sold_on);

create table sales_2025 partition of sales for values from ('2025-01-01') to ('2026-01-01');
create table sales_2026 partition of sales for values from ('2026-01-01') to ('2027-01-01');

create table products (
  id bigint generated always as identity primary key,
  sku text not null unique check (char_length(sku) <= 40),
  name text not null check (char_length(name) <= 100)
);

-- タグは tag1・tag2・tag3 の列にせず、子の表にする。同じタグの重なりは主キーで断る
create table product_tags (
  product_id bigint not null references products (id) on delete cascade,
  tag text not null check (char_length(tag) <= 30),
  primary key (product_id, tag)
);

-- 品目の分類は親の ID だけを持つ木。深さは再帰の WITH で読む（references/query-patterns.md の 5 節）
-- 同じ親の下に同じ名前を 2 つ置かない。根（parent_id が NULL）どうしも重ねない
create table categories (
  id bigint generated always as identity primary key,
  parent_id bigint references categories (id) on delete restrict,
  name text not null check (char_length(name) <= 50),
  unique nulls not distinct (parent_id, name)
);
