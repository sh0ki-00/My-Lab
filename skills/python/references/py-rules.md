# Python の決まり

> **3 行でわかる要約**
> 1. Python の 10 の決まりと、推す設定の全文です。設定は pyproject.toml（プロジェクトの設定ファイル）に書きます。
> 2. 検査の py-check は、既定で git diff の足した行だけを見ます。pyproject.toml だけは、差分ではなく中身を読みます。
> 3. 道具は、pyright・mypy（型の検査の道具）と ruff（静的検査の道具）です。入っていれば回し、無ければ構文木の照合だけで判定します。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 型ヒント | 引数・返り値・変数に書く型の注釈。動かすときには確かめず、型の検査の道具が読む |
| Any | どんな型とも合う型。付けた所から先は、型の検査が効かなくなる |
| object | すべての値の親の型。使う前に isinstance で形を確かめる必要がある |
| 型の絞り込み | isinstance や match で調べて、型の範囲を狭めること |
| 厳しい設定 | 型の検査を全部入れる設定。pyright は strict、mypy は strict = true |
| dataclass | 欄と型を書くだけでクラスを作る標準の仕組み。frozen=True で変えられなくなる |
| 構文木 | コードを木の形に読んだもの。文字列とコメントの中の語を、コードと取り違えない |
| ロックファイル | 依存するパッケージの版を 1 つに固定した記録。uv（版と依存を固定する道具）では uv.lock |

## 2. 10 の決まり

決まりは 10 個で、調査報告書の 11-1 節の表が元です。「検査」の列はどこで落とすかを示し、「ruff の規則」の列は同じ誤りを落とす ruff の規則の番号を示します。

| # | 決まり | 出どころ | ruff の規則 | 検査 |
|---|---|---|---|---|
| 1 | 公開する関数の引数と返り値に、型ヒントを書く | PEP 484（型ヒントの仕様） | ANN001、ANN201 | py-check の [型ヒント] |
| 2 | Any を使わない。外から来る値は object で受け、形を確かめてから型を付ける | PEP 484、ruff の規則の文書 | ANN401 | py-check の [Any] |
| 3 | `# type: ignore` には、規則の名前と理由を書く | mypy の文書、ruff の規則の文書 | PGH003 | py-check の [type-ignore] |
| 4 | 型の検査は厳しい設定で回し、0 件にする | mypy の文書、pyright の文書 | なし | py-check の [設定] と道具（入っていれば） |
| 5 | 引数の既定値に、リスト・辞書・集合を置かない | ruff の規則の文書 | B006 | py-check の [既定値] |
| 6 | 裸の `except:` を書かない。別の例外を投げるときは `from` を付ける | ruff の規則の文書 | E722、B904 | py-check の [except]（from は WARN） |
| 7 | シェルを通さない。`shell=True`・`os.system`・`eval`・`exec` を使わない | ruff の規則の文書 | S602、S307 | py-check の [shell] と [eval] |
| 8 | 外への呼び出しには timeout を付ける | ruff の規則の文書 | S113 | py-check の [timeout]（WARN） |
| 9 | まとまったデータは dataclass か検証つきの型で持ち、辞書を持ち回らない | Python の標準の文書 | なし | 人の確認 |
| 10 | 版と依存は pyproject.toml とロックファイルで固定する | PEP 621、uv の文書 | なし | py-check の [設定] |

決まり 7 の eval と exec は、調査報告書の表に後から足しました。文字列をコードとして動かす点が、シェルを通す誤りと同じだからです。決まり 9 の「検証つきの型」は、Pydantic（外から来た値を検証して型にするライブラリ）などを指します。

決まり 1 は、公開する関数とメソッドに掛けます。名前が `_` で始まる関数、関数の中の関数、`_` で始まるクラスのメソッドには掛けません。試験のファイルにも掛けません。試験のファイルと見なすのは、名前が test_ で始まるか _test で終わるファイル、名前が conftest のファイル、tests というディレクトリの下のファイルです。`__init__` は、返り値の型を求めません。

## 3. 推す pyproject.toml

推す設定の全文です。同じ中身が、雛形 `../templates/pyproject.toml` と完成例 `../examples/pyproject.toml` にもあります。3 か所の一致は、py-check の自己試験が確かめます。

```toml
[project]
name = "sample-app"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []

[tool.pyright]
typeCheckingMode = "strict"
pythonVersion = "3.12"

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "B", "ANN", "S", "PGH", "UP", "I"]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["ANN", "S101"]
```

設定ごとの理由は、次の表のとおりです。

| 設定 | 理由 | 出どころ |
|---|---|---|
| requires-python | 動かす Python の版の下限を 1 か所に書く。決まり 10 | PEP 621 |
| dependencies | 依存を 1 か所に書く。足したら、ロックファイルも一緒に置く | PEP 621、uv の文書 |
| typeCheckingMode = "strict" | 決まり 4。型の無い引数と、型の分からない値を誤りにする | pyright の文書（未確認。8 章） |
| pythonVersion と target-version | 型の検査と ruff が前提にする版を、requires-python と揃える | 社内の決め |
| line-length = 100 | 1 行の長さの上限。画面を 2 つ並べて読める幅にする | 社内の決め |
| select の E・F・B | 書き方の誤り、使っていない名前、決まり 5 と 6 | ruff の規則の文書 |
| select の ANN・S・PGH | 決まり 1 と 2、決まり 7 と 8、決まり 3 | ruff の規則の文書 |
| select の UP・I | 古い書き方を新しい書き方へ直す。import を並べる | ruff の規則の文書 |
| per-file-ignores | 試験では型ヒントを求めず、assert を許す | 社内の決め |

型の検査の既定は pyright で、承認の記録 A-28 の確認事項 3 で決まりました。プロジェクトに `[tool.mypy]` があれば mypy を使い、`strict = true` を求めます。両方の設定があるときも mypy を選び、先にあった設定は変えさせません。

## 4. pyproject.toml の読み方

py-check は、pyproject.toml を差分ではなく中身で読みます。読むのは、差分の Python のファイルからいちばん近い 1 つです。pyproject.toml そのものが差分にあるときも読みます。読み方の決めは次の 5 つで、どれも社内の決めです。

- `[project]` に requires-python が無ければ FAIL にする。
- 型の検査の設定が無ければ FAIL にする。見る場所は `[tool.mypy]`、`[tool.pyright]`、同じ場所の pyrightconfig.json の順です。
- 設定があっても厳しい設定でなければ FAIL にする。pyright は `typeCheckingMode = "strict"`、mypy は `strict = true` を求める。
- dependencies に 1 つでも依存があり、同じ場所にロックファイルが無ければ WARN にする。ロックファイルと見なす名前は、下の表の 5 つです。
- 対象のディレクトリまで上っても pyproject.toml が無いときは、FAIL ではなく WARN にする。1 本だけのスクリプトを許すためです。

| 道具 | ロックファイルの名前 |
|---|---|
| uv | uv.lock |
| Poetry | poetry.lock |
| PDM | pdm.lock |
| Pipenv | Pipfile.lock |
| pip | requirements.txt |

TypeScript の検査は、設定ファイルが無いと FAIL にします。Python で WARN に留める理由は、設定ファイルの無い 1 本のスクリプトが多いことです。このリポジトリにも、python のスキルの見本と試験の材料を除けば、pyproject.toml は 1 つもありません。

## 5. 構文木の照合の決まり

py-check は、Python の標準の ast（構文木を作る部品）でコードを読みます。文字列とコメントの中の `shell=True` や `eval(x)` では落ちません。読めないファイルは、[構文] の FAIL になります。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [型ヒント] | `def load(path):`、`def load(path: str):`（返り値が無い） | `def _load(path):`、関数の中の関数、試験のファイル |
| [Any] | 注釈の中の Any（`x: Any`、`list[Any]`、`-> typing.Any`） | 文字列とコメントの中の語、注釈でない所の名前 |
| [type-ignore] | `# type: ignore`、理由の無い `# type: ignore[arg-type]` | `# type: ignore[arg-type]  古い部品が型を持たないため` |
| [既定値] | `items=[]`、`seen={}`、`tags=set()`、`rows=list()` | `items=()`、`name=None`、`step=1` |
| [except] | 裸の `except:`（FAIL）、`raise X("…")` に from が無い（WARN） | `raise X("…") from err`、受けた例外をそのまま投げる `raise err` と `raise` |
| [shell] | `shell=True`、`os.system(…)`、`os.popen(…)` | `subprocess.run(["ls", name], check=True)` |
| [eval] | `eval(…)`、`exec(…)` | `ast.literal_eval(…)`、`json.loads(…)` |
| [timeout] | timeout の無い `requests.get(…)` と `urlopen(…)`（WARN） | `requests.get(url, timeout=3)`、`urlopen(url, timeout=3)` |

[timeout] が見る呼び出しは、requests の 8 つと urlopen です。8 つは get・post・put・patch・delete・head・options・request を指します。httpx（HTTP を呼ぶライブラリ）は、既定で打ち切りの時間を持つので見ません。別名を付けた import（`import requests as rq`）は追いません。ruff が入っていれば、S113 が拾います。

## 6. 許す注釈の形

許す注釈は `py-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。許せる決まりは、型ヒントの欠け・Any・from の無い投げ直し・timeout の欠けの 4 つです。理由の無い `py-check-ok:` は効きません。次の例は、外のライブラリが Any を返すときの書き方です。

```python
def dump(raw: Any) -> None:  # py-check-ok: 外の部品が Any を返し、ここでは形を確かめないため
    del raw
```

`# type: ignore` は、規則の名前と理由の両方を書けば通り、理由は同じ行の後ろか、すぐ上のコメントだけの行に書きます。裸の except・変えられる既定値・shell・eval には許す注釈が無いので、書き方を直します。

## 7. 範囲と道具

範囲は 2 つで、古いコードで検査が数百件鳴るのを避けるために、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

どちらの範囲でも、対象から見た道筋に `fixtures` を含むファイルは見ません。試験の材料で、わざと決まりを破った負例を置くからです。`.venv`・`node_modules`・`build` などの、作られたファイルの置き場も見ません。

道具は 3 つで、設定と道具の両方があるときだけ、PATH から探して回します。対象の `.venv/bin` の物は動かしません。他人の PR を検査するとき、PR の中の実行ファイルが動いてしまうからです。mypy は対象の設定を読み、設定に書いたプラグインも動かすので、他人の PR では設定の差分を先に読みます。

| 道具 | 回す条件 | 回し方 |
|---|---|---|
| mypy | `[tool.mypy]` がある | `mypy --no-error-summary --no-color-output --show-error-codes .` |
| pyright | `[tool.pyright]` か pyrightconfig.json がある | `pyright --outputjson` |
| ruff | `[tool.ruff]` か ruff.toml がある | `ruff check --output-format concise --no-fix .` |

差分の範囲で FAIL になるのは、足した行に当たる指摘だけです。差分の外の指摘は、件数を INFO の 1 行で出します。道具が無ければ、その旨を INFO の 1 行で出したうえで、構文木の照合だけで判定します。道具を入れる時期は、依頼者の承認のあとです。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行です。最後は `RESULT: PASS|FAIL py-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行で終わります。

## 8. 確かめた物と、確かめていない物

ruff の規則の番号と名前は、2026-12-06 に ruff の規則の文書で確かめました。mypy の `--strict` が含む検査も、同じ日に mypy の文書で確かめました。次の 2 つは、文書で確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| pyright の `typeCheckingMode = "strict"` と `[tool.pyright]` の書き方 | pyright の文書のページを、道具で読めなかった | pyright を入れて、雛形で `pyright --outputjson` を回す |
| pyproject.toml の `[tool.mypy]` に書く `strict = true` | mypy の設定ファイルのページを開いていない | mypy を入れて、`[tool.mypy]` の雛形で回す |

道具の出力の読み方も、本物の道具では確かめていません。手元に 3 つの道具が入っていないので、自己試験は、決まった出力を返す代わりのスクリプトで確かめます。

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

- PEP 484「Type Hints」。https://peps.python.org/pep-0484/
- PEP 621「Storing project metadata in pyproject.toml」。https://peps.python.org/pep-0621/
- ruff の規則の文書。https://docs.astral.sh/ruff/rules/
- mypy の文書「The mypy command line」。https://mypy.readthedocs.io/en/stable/command_line.html
- uv の文書。https://docs.astral.sh/uv/
- Python の標準の文書「dataclasses」。https://docs.python.org/3/library/dataclasses.html
