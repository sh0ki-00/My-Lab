# スキルの形と、足す手順の決まり

> **3 行でわかる要約**
> 1. スキルを足すときの決まり 6 つ（1〜5 と 11）と、8 段の手順の理由をまとめた文書です。
> 2. 1〜3 は check-skill が、4・5・11 は skill-author-check が落とします。
> 3. 公式の手引きと違う所は、今のリポジトリの決まりに合わせました。違いは 4 節にあります。

## 1. 用語

この文書でくり返し使う語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| スキル | `skills/<名前>/` の一式。SKILL.md と、参考資料・雛形・完成例・検査・評価の例の 5 つのディレクトリ |
| frontmatter | SKILL.md の頭の `---` で囲んだ欄。名前（name）と説明文（description）を書く |
| 説明文 | AI がスキルを選ぶときに読む文。何をするかと、いつ使うかを書く |
| 評価の例 | スキルが効いたかを確かめる例題。`evals/` に置き、`evals/run.sh` が回す |
| 登録 | 足したスキルを、AGENTS.md の表と振り分けの規則に載せること |
| 振り分けの規則 | 依頼の文からスキルを選ぶ表。`skills/secretary/scripts/routing-rules.tsv` |

## 2. 決まり

決まりは 11 個あり、この文書は形と登録の 6 つを受け持ちます。検査のスクリプトの守り（6〜10）は `checker-rules.md` にあります。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | 名前は英小文字・数字・ハイフンで 64 字以内にし、ディレクトリの名前と同じにする | 公式の手引き（出典 1） | check-skill |
| 2 | 説明文は 1〜1024 字で、何をするかといつ使うかを書く。足すときは、先に今の字数を数える | 公式の手引き、PR #49 の作業 | check-skill |
| 3 | SKILL.md は 150 行以内にし、詳しい中身は references に置く | 公式の手引きは 500 行。このリポジトリは 150 行 | check-skill |
| 4 | 参考資料は全部 SKILL.md から名前で指す。100 行を超える参考資料は、頭に「3 行でわかる要約」の引用を置く | 公式の手引き（参照は 1 段まで、長い資料に目次） | skill-author-check の [参照]（要約の欠けは WARN） |
| 5 | 評価の例は 3 つ以上にし、決まりの文書より先に書く | 公式の手引き | skill-author-check の [評価] |
| 11 | 足したスキルを AGENTS.md の表に載せる。振り分けの規則にも載せるか、載せない理由を SKILL.md に書く | PR #49 の 52016a3 | skill-author-check の [登録]（振り分けの方は WARN） |

2 番の上限で止まりやすいのは、今あるスキルに語を足すときです。PR #49 では、architect・backend・security・infra の説明文が元から 1020 字前後でした。足すときは、先に `python3 -I tools/lib/check_skill.py skills/<名前>` で字数を見て、今の文を縮めます。

11 番の振り分けの規則に載せないのは、依頼の文から選ばないスキルです。主人格の下地（secretary）や、ほかのスキルから呼ばれる下地（reviewer など）がこれに当たります。SKILL.md の「いつ使うか」に「振り分けに載せない」と理由を書くと、WARN が消えます。

## 3. 8 段の手順の理由

手順は SKILL.md の「手順」の節にあり、ここでは順番の理由だけを書きます。

| 段 | すること | 先に置く理由 |
|---|---|---|
| 1 | 重なりを調べる | 同じ受け持ちのスキルが 2 つあると、振り分けがどちらかに偏る |
| 2 | 評価の例を先に書く | 決まりを書いてから例を作ると、決まりに合わせた例しか出てこない（公式の手引き） |
| 3 | 決まりを書く | 検査の名前と出どころを、表の 1 行に決めてから書く |
| 4 | 検査を書く | 雛形の `templates/x_check.py` を写すと、道具と引数の守りが最初から入る |
| 5 | 雛形と完成例を書く | 完成例は、自分の検査を通る形で書く。通らない完成例は、決まりの誤りを示す |
| 6 | 登録する | 登録を忘れると、依頼から読まれないスキルになる |
| 7 | 確かめる | check-skill、skill-author-check、`tools/verify-all.sh --fast` の順。軽い物から回す |
| 8 | 添削を受ける | 書いた本人は、自分の文の抜けに気づけない |

## 4. 登録の 5 か所

新しいスキルの登録は、次の 5 か所です。PR #49 では、その PR の段 2〜11 の分を、最後の 1 個の commit（52016a3）でまとめて足しました。

| ファイル | 足す物 | 確かめ方 |
|---|---|---|
| `AGENTS.md` | チームの表の行か、「共通の下地」の行に、名前をバッククォートで足す | skill-author-check の [登録] |
| `skills/secretary/scripts/routing-rules.tsv` | 依頼の語の正規表現と、役割・スキル・名前・印の 5 列の行 | `bash skills/secretary/scripts/route.sh '<依頼の文>'` |
| `skills/secretary/evals/routing-cases.tsv` | 依頼の文と、選ばれるべき役割の行。由来のコメントを 1 行添える | `bash skills/secretary/evals/run.sh` |
| `skills/secretary/scripts/secretary_check.py` | `ROUTE_SKILL_CASES` に、依頼の文と選ばれるべきスキルの組 | `bash skills/secretary/scripts/route.sh --selftest` |
| `skills/secretary/references/intake-and-routing.md` | 振り分け表に、依頼の語とスキルの行 | 振り分けの試験の全部が PASS |

## 5. 公式の手引きとの違い

公式の手引き（出典 1）と違う所は 3 つで、どれもこのリポジトリの今の決まりに合わせました。

| 項目 | 公式の手引き | このリポジトリ | 理由 |
|---|---|---|---|
| SKILL.md の長さ | 500 行より短く | 150 行以内 | check-skill の今の上限。詳しい中身は references に置く |
| 長い参考資料の頭 | 100 行を超えたら目次 | 3 行の要約 | 資料の型（`.company/rules/documents.md`）が、要約から始める決まり |
| 参照の深さ | SKILL.md から 1 段まで | 参考資料は全部 SKILL.md から名前で指す | 「1 段まで」は機械で見にくい。名前で指せば 1 段になる |

## 6. 出典

参照日は 2026-12-06 です。

| 番号 | 題名 | 発行元 | URL か場所 |
|---|---|---|---|
| 1 | Skill authoring best practices | Anthropic | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices |
| 2 | superpowers の README（writing-skills の名前と 1 行の説明） | obra | https://raw.githubusercontent.com/obra/superpowers/main/README.md |
| 3 | PR #49 の commit（52016a3 ほか） | このリポジトリ | `git log` |

## 7. 確かめていない物

superpowers の writing-skills は、名前と 1 行の説明だけを読み、本文は開いていません。公式の手引きは、本文の決まりと最後の確認表を読みました。
