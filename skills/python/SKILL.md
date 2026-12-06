---
name: python
description: Python を、型で誤りを止める書き方で書く。公開する関数の引数と返り値に型ヒントを書き、Any を使わずに外の値を object で受けて確かめる。type ignore には規則の名前と理由を書き、型の検査（既定は pyright の strict。mypy の設定があれば mypy の strict）を pyproject.toml に書く。引数の既定値にリストや辞書を置かず、裸の except を書かず、投げ直しには from を付ける。shell=True・os.system・eval・exec を使わず、外への呼び出しに timeout を付け、まとまったデータは dataclass で持ち、版と依存は pyproject.toml とロックファイルで固定する。py-check が git diff の足した行を構文木で見て、pyproject.toml の中身を読み、mypy・pyright・ruff は入っていれば回す。バックエンドが主に使い、道具のスクリプトを書く役割も使う。Use when writing or reviewing Python code, setting up pyproject.toml, adding type hints, removing Any, or checking a diff of .py files. Triggers: Python, python, pyproject, 型ヒント, 型ヒントを付けて, Python の型, Any を消して, mypy, pyright, ruff, py-check, .py.
---

# python — 型で誤りを止め、差分の行を py-check で確かめる

## いつ使うか

Python のコードを書くとき、直すとき、レビューするときに使う。pyproject.toml を新しく置くときや、型ヒントを付ける依頼も同じである。API とデータの実装は `backend` の手順の中から、このスキルを開く。道具のスクリプトを Python で書く役割も、書く前に開く。

## 先に読むもの

- `references/py-rules.md`（10 の決まりと出どころ、推す pyproject.toml の全文、読み方、構文木の照合の決まり、許す注釈の形、範囲と道具、確かめていない物）。
- `templates/pyproject.toml`（写す設定）と `examples/py-example.md`（完成例の説明。本体は `examples/src/` の 4 つの Python のファイル）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 型が、外から来た値の形まで守っているか。外の値は object で受け、isinstance で確かめてから使う。
2. 種類の足し忘れを、型が止めるか。種類ごとにクラスを分け、match の最後で assert_never を呼ぶ。
3. 型の検査を黙らせている所（type ignore、py-check-ok）に、なぜ正しいかの理由が書いてあるか。
4. 古いコードを直していないか。検査の既定は差分の行だけで、依頼の外のファイルは変えない。
5. 回していない道具の結果を書いていないか。pyright が無いなら「pyright は回していない」と書く。

## 手順

1. 対象のディレクトリに pyproject.toml があるかを見る。プロジェクトで無ければ `templates/pyproject.toml` を写す。`[tool.mypy]` があれば pyright に替えず、`strict = true` を足す。足す前に、依頼の範囲に設定の変更が入るかを確かめる。終わりの印: requires-python と、型の検査の厳しい設定が書いてある。1 本だけのスクリプトには置かなくてよい。
2. 型から書く。外の値の型は object、まとまったデータは `@dataclass(frozen=True)`、種類はクラスのユニオンにする。公開する関数には、引数と返り値の型を書く。
3. 実装する。既定値にリストや辞書を置かず、None にして関数の中で作る。例外は型を書いて受け、別の例外に替えて投げるときは `from err` を付ける。コマンドは引数のリストで渡し、外への呼び出しには timeout を付ける。
4. 検査を通す。`bash skills/python/scripts/py-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。終わりの印: `RESULT: PASS py-check`。WARN は、直すか、直さない理由を報告に書く。
5. 道具の結果を写す。INFO の行で mypy・pyright・ruff が無いと出たら、そのまま報告に写す。道具は入れず、入れる提案は承認の判断として返す。
6. ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コードと pyproject.toml | リポジトリ（依頼で決まった置き場） | 呼んだ役割（`backend` など）、レビューの人 |
| py-check の RESULT と INFO の行 | 完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| 道具の導入の提案（mypy、pyright、ruff が無いとき） | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に .py があれば同じ py-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- Any を書くこと。要るときは `py-check-ok: <理由>` の注釈を付け、理由の無いまま通さない。
- 規則の名前と理由の無い `# type: ignore` を書くこと。
- `shell=True`・`os.system`・`eval`・`exec` を書くこと。この 4 つに、許す注釈は無い。
- 検査を通すために、依頼の外の古いコードを直すこと。`--all` の結果を、差分の結果として報告すること。
- 型の検査を回していないのに「型の誤りは無い」と書くこと。承認なしに mypy・pyright・ruff を入れること。

## 提出前の確認

1. `bash skills/python/scripts/py-check.sh --base <ブランチ> <ディレクトリ>` が PASS（型ヒント、Any、type ignore、既定値、裸の except、shell、eval、pyproject.toml の設定）。
2. WARN（from の無い投げ直し、timeout の欠け、ロックファイルの欠け）を直したか、直さない理由を書いた。
3. INFO の行（道具が無い、差分の外にある指摘の件数）を、報告にそのまま写した。
4. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
