-- 雛形: 問い合わせの .sql（基準は PostgreSQL 16）。<…> を埋め、要らない行は消す。
-- 書いたら bash skills/sql/scripts/sql-files-check.sh <この .sql> を通す（中で backend の sql-check と schema-check を呼ぶ）。
-- 決まりは skills/sql/references/query-rules.md、型は skills/sql/references/query-patterns.md。

-- <番号>. <何を返すか。1 文で>
--    引数: $1 = <意味>、$2 = <意味>（時刻の範囲は >= と < の半開区間）
--    読む表: <表の名前>（並びと絞り込みに合うインデックス: <インデックスの名前>）
--    分離レベル: <Read Committed など。Repeatable Read と Serializable なら 40001 で再試行する回数>
--    使った型: <三値論理 / ウィンドウ関数 / CASE 式 / 関係の割り算 / 再帰の WITH / なし>
select <列を名指しで並べる。SELECT * にしない>
from <表> <別名>
where <条件。NULL は IS NULL か IS DISTINCT FROM で比べる>
order by <並びの列>, <主キー>
limit $<番号>;

-- 書き込みの文は列名を書く
insert into <表> (<列>, <列>)
values ($1, $2);
