-- 負例: schema-check.sh が表の設計の 3 つの決まりで落とす表（架空）。
-- 年ごとの表、番号つきの列、業務のキーの無い代わりの鍵。

create table sales_2025 (
  receipt_no text primary key check (char_length(receipt_no) <= 30),
  amount_yen bigint not null check (amount_yen >= 0)
);

create table products (
  id bigint generated always as identity primary key,
  sku text not null check (char_length(sku) <= 40),
  tag1 text,
  tag2 text,
  tag3 text
);
