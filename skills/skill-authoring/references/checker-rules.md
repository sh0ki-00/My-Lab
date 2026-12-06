# 検査のスクリプトの守り

> **3 行でわかる要約**
> 1. 検査のスクリプトを書くときの決まり 5 つ（6〜10）と、そのもとになった PR #49 の直しをまとめた文書です。
> 2. 検査は他人の PR のツリーでも回るので、ツリーの中の物を信じない作りにします。雛形 `templates/x_check.py` に、その作りが入っています。
> 3. skill-author-check は 6・7・8・10 を落とします。9 は形が道具ごとに違うので、査読役が見ます。

## 1. 用語

この文書でくり返し使う語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| 対象のツリー | 検査が読むリポジトリの作業ツリー。他人の PR を検査するときは、他人が書いた物 |
| 道具 | 検査が中で回す外の命令。eslint、ruff、clang-tidy、buf など |
| semgrep | `tools/verify-all.sh --full` が回す、コードの静的検査の道具。自前の規則は `tools/semgrep/company.yml` |
| shellcheck | シェルスクリプトの誤りを探す道具 |
| gitleaks | リポジトリの中の鍵を探す道具 |
| 自己試験 | 検査が、正例と負例で自分を確かめる仕組み。`--selftest` で回す |
| 構文木 | Python のコードを、文字列ではなく構造で読んだもの。説明の文の中の語と、呼び出しの引数を分けられる |
| 許す形の一覧 | 安全と分かっている形だけを並べ、外れた物を全部止める作り。危ない形を並べる作りの逆 |

## 2. 決まり

決まりは 5 つで、どれも PR #49 の査読で見つかった穴から来ています。commit の番号は、直した commit です。

| # | 決まり | 起きたこと | 直した commit | 検査 |
|---|---|---|---|---|
| 6 | 検査は自己試験を持ち、決まりごとに正例と負例を 1 つずつ置く | 決まりを足すたびに、誤って鳴る所と、すり抜ける所が出た | 各段の commit | skill-author-check の [自己試験] |
| 7 | 外の道具は PATH からだけ探す。対象のツリーの中の実行ファイルを動かさない | py-check が、対象のツリーの `.venv/bin` の道具を動かしていた | 4e3bc69 | skill-author-check の [道具] |
| 8 | 道具に渡すファイルの名前の頭は `./` にする。git diff には `--no-renames` を付ける | ci-check が、`-` で始まる名前を道具の指定と取り違え、名前を変えたファイルを見落としていた | 6e4bf15 | skill-author-check の [引数] |
| 9 | 対象のツリーの設定を読む道具は、安全と分かっている形だけを通す。外れたら回さず WARN にする | clang-tidy と buf が、ツリーの設定からプラグインを読めた。危ない形を並べる作りは、4 回直しても穴が残った | ae09b69、a5b47d8、68dce05、88e8cac、c005dd4 | 人の確認（査読役） |
| 10 | .sh には実行権限を付ける。負例に置く作り物の鍵は、semgrep の鍵の式に当たらない形にする | 実行権限の付け忘れを check-skill が落とし、負例の鍵を `--full` の semgrep が落とした | PR #49 の作業 | check-skill と skill-author-check の [作り物] |

同じ決まりは、言語ごとの参考資料にも分かれて書いてあります。この文書は、その 5 本を出どころとして指すだけで、5 本は変えません。

| 言語 | 書いてある場所 |
|---|---|
| Python | `skills/python/references/py-rules.md` の道具の節 |
| シェル | `skills/shell/references/sh-rules.md` の shellcheck の節 |
| TypeScript | `skills/typescript/references/ts-rules.md` の道具の節 |
| gRPC | `skills/backend/references/graphql-grpc.md` の buf の節 |
| C | `skills/c/references/c-rules.md` の clang-tidy の節 |

## 3. 雛形の 4 つの関数

雛形 `templates/x_check.py` の次の 4 つの関数は、決まり 7 か 8 を受け持つので、書き換えずに使います。

| 関数 | 受け持つ決まり | していること |
|---|---|---|
| `find_tool` | 7 | PATH から、相対の道筋と対象のツリーの中の道筋を除いてから `shutil.which(name, path=…)` で探す |
| `changed_files` と `added_lines` | 8 | git diff に `--no-renames` を付け、名前を変えたファイルも新しい名前で全部見る |
| `run_tool` | 8 | ファイルの名前の頭を `./` にし、`timeout` を付けて回す |

## 4. 設定を読む道具（決まり 9）

決まり 9 は、道具ごとに設定の形が違うので機械では落とさず、PR #49 で落ち着いた次の 2 つの作りを写して作ります。

| 道具 | 作り | 場所 |
|---|---|---|
| clang-tidy | ビルドの設定（compile_commands.json と compile_flags.txt）の引数が全部、許す形の式（`RX_SAFE_ARG`）に当たるときだけ回す。決まりは `--config` で渡し、ツリーの .clang-tidy を読ませない | `skills/c/scripts/c_check.py` の `config_is_risky` |
| buf | 設定（buf.yaml と buf.work.yaml）の鍵が全部、許す鍵の一覧（`BUF_SAFE_KEYS`）にあり、値が素の語のときだけ回す | `skills/backend/scripts/graphql_grpc_check.py` の `buf_line_ok` |

`-fplugin` や `plugins` の鍵のように、危ない形を並べて止める作りは使いません。PR #49 では、並べ漏れた形が査読のたびに見つかったので、4 回直しました。

## 5. skill-author-check の見る物と、許す書き方

skill-author-check は 7 つの札で落とし、`scripts/` の .py は構文木で読んで、呼び出しの引数だけを見ます。説明の文や試験の中で `node_modules/.bin` に触れても、落としません。

引数を付けずに回すと、比べる先（既定は main、`--base` で変える）との分岐点から、新しく足したスキルだけを見ます。まだ commit していないファイルと、git に入っていないファイルも含めます。ディレクトリを渡せばそのスキルだけを見て、`--all` は skills の全部を数えるだけです。

| 札 | 見る物 | 重さ |
|---|---|---|
| [参照] | references の .md の名前が、SKILL.md に無い | FAIL |
| [参照] | 100 行を超える参考資料の頭 6 行に、「3 行でわかる要約」の語が無い | WARN |
| [評価] | evals の中で、run.sh のほかのファイルが 3 つ未満 | FAIL |
| [自己試験] | `scripts/*.sh` に `--selftest` の語があるか | FAIL |
| [道具] | `subprocess` の 1 つ目の引数が、ツリーの中の道筋か、道具の名前そのものか | FAIL |
| [道具] | `shutil.which` に `path=` が無いか | WARN |
| [道具] | .sh の行が、`node_modules/.bin` などの中の実行ファイルを動かしているか | FAIL |
| [引数] | git の diff の呼び出しに `--no-renames` があるか（.py と .sh） | FAIL |
| [引数] | `[道具, …, *ファイル]` の形で回すファイルに、`./` を付けた跡があるか | WARN |
| [作り物] | evals・examples・templates の、semgrep が見る言語のファイルに、semgrep の鍵の式に当たる行があるか | FAIL |
| [登録] | AGENTS.md に、バッククォートで囲んだ名前が無い（skills の直下のスキルだけ） | FAIL |
| [登録] | 振り分けの規則に名前が無く、SKILL.md に「振り分けに載せない」の語も無い | WARN |

誤って鳴らないように、次の書き方は落としません。誤検出が出たら、検査を直す前に、この表に足すかを決めます。

| 書き方 | 例 | 理由 |
|---|---|---|
| 名前のまま渡してよい 8 つの道具 | git・bash・sh・ps・lsof・ss・env・uname（`BARE_TOOLS_OK`） | プロジェクトごとに入れる道具ではなく、ツリーの中に置かれない。grep や python3 などのほかの名前は、PATH から探した道筋を変数で渡す |
| 絶対の道筋の道具 | /usr/bin/true のように / で始まる道筋 | PATH を通らない |
| Python 自身 | `[sys.executable, …]` | 検査を回している Python と同じ物 |
| semgrep が見ない文書 | .md の中の鍵の形 | semgrep の規則の言語（javascript・typescript・python・bash）の外 |

鍵の形が要る負例は、リポジトリに置かず、評価の `run.sh` の中で一時のディレクトリに書きます。置いたファイルは、`--full` の semgrep が落とすためです。書き方は `evals/run.sh` の負例の所にあります。

## 6. 今のスキルに当てたときの数

`--all` は、今のスキルを数えるだけで FAIL にしません。2026-12-06 に回した結果は、NOTE 13 行・WARN 11 行でした。

| 札 | 数 | 中身 |
|---|---|---|
| [評価] | NOTE 7 | catchup・ceo・git-review・reply・reviewer・sql・tdd の evals は、run.sh のほかのファイルが 1〜2 本 |
| [参照] | NOTE 2 | `skills/ja-fluent/references/sources.md` と `skills/ja-professor/references/sources.md` は、SKILL.md から名前が出ない |
| [引数] | NOTE 2 | `agent_design_check.py` と `mcp_config_check.py` の git diff に `--no-renames` が無い |
| [道具] | NOTE 1、WARN 8 | `attack_run.py` が gitleaks を名前のまま回す。8 か所の `shutil.which` に `path=` が無い |
| [登録] | NOTE 1、WARN 3 | catchup は AGENTS.md の表に無い。secretary・reviewer・ja-fluent は振り分けの規則に無い |

既定の対象は新しく足したスキルだけなので、この数は終わりの検証を止めません。直すかどうかは、依頼者が決めます。

## 7. 検査で見えないこと

決まり 9 の許す形の一覧が、道具の本当の危ない形を全部外しているかは、検査では分かりません。査読役が `skills/reviewer/references/checklist.md` の観点で見ます。検査で見えない所は、ほかに 3 つあります。

- `./` の跡は、ファイルの中のどこかにあれば通すので、全部の呼び出しに付いているかまでは見ません。
- [自己試験] は `--selftest` の語があるかだけを見て、正例と負例の数は数えません。
- `from subprocess import run` の形で呼ぶと、[道具] は見ません。`subprocess.run` の形で書きます。
