# 手順の記録: skill-authoring を足したとき

> **3 行でわかる要約**
> 1. このスキル skill-authoring を、SKILL.md の 8 段の手順で足したときの記録です。数と結果は、2026-12-06 に実際に回した値です。
> 2. 止まったのは 6 か所で、どれも検査か添削が見つけました。誤って鳴る所は、`--all` で今のスキルに当てて見つけました。
> 3. 次のスキルを足すときは、この表の「止まった所」を先に読みます。

## 1. 段ごとの記録

段は SKILL.md の「手順」の 8 段で、どの段も、回した命令と、その結果の行を残しました。

| 段 | したこと | 回した命令 | 結果 |
|---|---|---|---|
| 1 重なり | 28 のスキルと振り分けの規則に、スキルを足す手順の受け持ちが無いことを見た | `ls skills`、`grep -n スキル skills/secretary/scripts/routing-rules.tsv` | 受け持ちは無い。規則の中の「スキル」は説明の行だけ |
| 2 評価の例 | 7 つの札を 1 つずつ破った負例 `all-broken` と、誤って鳴りやすい正例 `quiet-skill` を先に置いた | `bash evals/run.sh` | 負例は全部落ち、正例は通った。このスキル自身の 3 件は、まだ無いので落ちた（15/18） |
| 3 決まり | 決まり 11 個を、形と登録（`authoring-rules.md`）と検査の守り（`checker-rules.md`）に分けた | `bash tools/check-file.sh references/*.md` | 用語の説明の欠け 3 件（semgrep ほか）を直して PASS |
| 4 検査 | `skill_author_check.py` を書いた。.py は構文木で読む | `bash scripts/skill-author-check.sh --selftest`、`code-check.sh --base main` | 自己試験は PASS。code-check は入れ子 4 段で FAIL 1 件 |
| 5 雛形と完成例 | 検査の雛形と、雛形から作った見本のスキル `sample-lint` を書いた | `bash templates/x-check.sh --selftest`、`bash examples/sample-lint/evals/run.sh` | 雛形の自己試験が 1 回 FAIL。見本の評価は 5/5 |
| 6 登録 | 登録の 5 か所（AGENTS.md、振り分けの規則、試験の例 2 か所、振り分け表）に足した | `bash skills/secretary/scripts/route.sh --selftest`、`bash skills/secretary/evals/run.sh` | 65 例 PASS。振り分けは 145/145 |
| 7 確かめる | 3 つの検査を軽い順に回した | `check_skill.py`、`skill-author-check.sh`、`tools/verify-all.sh --fast` | check-skill と skill-author-check は PASS。`--fast` の 1 回目は FAIL 2 種類（2 節） |
| 8 添削 | SKILL.md と参考資料と、この記録だけを editor に渡した | editor | 1 回目は「出せない」で、必須の指摘 6 件（2 節） |

## 2. 止まった所と直し方

止まった 6 か所は、どれも直す前に原因を 1 つに絞りました。

| 止まった所 | 見つけた物 | 原因 | 直し方 |
|---|---|---|---|
| 入れ子が 4 段 | code-check の [入れ子] | 作り物の鍵を探す関数が、ディレクトリ・ファイル・行の 3 重の繰り返しだった | 行を見る部分を、別の関数 `fake_key_lines` に分けた |
| 雛形の自己試験が FAIL | `templates/x-check.sh --selftest` | 落ちてはいけない正例の文に、落とす語 FIXME が入っていた | 正例を「直したあとの行」に変えた |
| OS の道具まで鳴った | `--all` で NOTE 23・WARN 23 | 道具の名前を直に渡す決まりが、bash・ps・lsof にも当たった | OS に元からある道具を許す一覧に入れた |
| `./` の跡の WARN が多すぎた | `--all` の [引数] の WARN 9 本 | 変数で回す呼び出しを、全部「道具にファイルを渡す」と数えていた | `[道具の変数, …, *ファイル]` の形の呼び出しだけを数えた |
| `--fast` の文体と参照で FAIL | 終わりの検証の 2 と 8 | 見本のスキルの文書を Python で書いたので、編集の直後の検査が掛からなかった。参考資料は、置き場の無いファイル名をバッククォートで書いていた | 文書に要約と導入の文を足し、`tools/check-file.sh` を自分で回した。ファイル名は道筋で書くか、バッククォートを外した |
| 添削で「出せない」 | editor の必須の指摘 6 件 | 文書の「OS の道具」が、検査の許す 8 つの名前と合っていなかった。鍵の形が要るときの答えが 2 つあった。手順に、ディレクトリを作る段が無かった | 8 つの名前を書き、鍵は評価の中で一時のディレクトリに書く 1 つにした。手順の 1・2・4 段に、写す物と名前の変え方を足した |

直したあとの `--all` は、NOTE 13 行・WARN 11 行です。中身は `references/checker-rules.md` の 6 節にあり、今のスキルの抜けとして報告しました。直してはいません。
