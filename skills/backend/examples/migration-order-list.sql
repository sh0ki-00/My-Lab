-- 完成例: 出荷した担当の列を足す移行（架空の題材。基準は PostgreSQL 16）。
-- sql-check.sh が通る形の見本。段ごとに別のリリースで流す（足す・移す・締める）。
-- staff は担当の表で、この完成例の外にある。

set lock_timeout = '10s';
set statement_timeout = '1h';

-- 段 1: NULL を許して列を足す。既存の行は書き直さない
alter table orders add column shipped_by bigint;

-- 段 1: 外部キーは NOT VALID で足し、既存の行はまだ確かめない
alter table orders add constraint orders_shipped_by_fkey
  foreign key (shipped_by) references staff (id) on delete set null not valid;

-- 段 1: インデックスはトランザクションの外で、書き込みを止めずに作る
create index concurrently orders_shipped_by_idx on orders (shipped_by);

-- 段 2: 既存の行を埋め終えたあと、別の段で確かめる
alter table orders validate constraint orders_shipped_by_fkey;

-- 段 3: 古い列を読む実装が 0 になったことを確かめてから消す（この完成例では消す列は無い）
