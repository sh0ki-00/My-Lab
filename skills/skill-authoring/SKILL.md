---
name: skill-authoring
description: スキル（SKILL.md と参考資料・雛形・完成例・検査・評価の例の一式）を足すときと、検査のスクリプトを書くときの手順と守り。足す前に今のスキルと振り分けの表で重なりを調べ、評価の例を 3 つ以上先に書き、参考資料・雛形・完成例・検査の順で作る。説明文は 1024 字以内で何をするかといつ使うかを書き、SKILL.md は 150 行以内、参考資料は全部 SKILL.md から名前で指し、100 行を超える参考資料は 3 行の要約から始める。検査は自己試験を持ち、外の道具は PATH からだけ探し、渡すファイル名の頭を ./ にし、git diff に --no-renames を付け、対象のツリーの設定は安全と分かっている形だけを通す。足したスキルは AGENTS.md の表と振り分けの規則に載せる。skill-author-check が新しく足したスキルを見て、check-skill の形の検査と合わせて落とす。Use when adding a new skill or a new checker script to this kit, editing a SKILL.md, writing evals or selftests, or reviewing a checker that runs external tools on someone else's tree. Triggers: スキルを足す, スキルを作る, 新しいスキル, SKILL.md, 検査を足す, 検査を書く, 検査のスクリプト, 自己試験, selftest, evals, skill-author-check, check-skill.
---

# skill-authoring — スキルと検査を、同じ所で止まらずに足す

スキルを足す作業は、同じ所で何度も止まってきた。PR #49 の 21 個の commit のうち、8 個は査読のあとの直しだった。直した中身は、検査が外の道具を動かすときの守りと、雛形の受け取りの大きさである。このスキルは、その決まりを手順と雛形と検査にまとめ、次のスキルで最初から守れるようにする。

## いつ使うか

新しいスキルを足すとき、今のスキルに検査のスクリプトを足すとき、SKILL.md の説明文を直すときに使う。評価の例や自己試験を書くときと、他人のツリーで道具を回す検査のレビューにも使う。スキルの中身の決まり（言語ごとの書き方など）は、それぞれのスキルが受け持つ。

## 先に読むもの

- `references/authoring-rules.md`（スキルの形と登録の決まり 1〜5・11、8 段の手順の理由、登録の 5 か所、公式の手引きとの違い）。
- `references/checker-rules.md`（検査のスクリプトの守り 6〜10、PR #49 の直し、skill-author-check の見る物と許す書き方）。
- `templates/SKILL.md`（SKILL.md の型）、`templates/x_check.py` と `templates/x-check.sh`（検査の型）、`templates/run.sh`（評価の型）。
- `examples/sample-lint/`（雛形から作った小さな完成例のスキル）と `examples/authoring-example.md`（このスキルを足したときの手順の記録）。

## 判断の観点

1. 同じ受け持ちのスキルが、もう無いか。あるなら、新しいスキルではなく、今のスキルに決まりと検査を足す。
2. 説明文に、何をするかといつ使うかの両方があるか。依頼に出る語が Triggers にあるか。
3. 決まりの全部の行に、出どころと検査の名前があるか。機械で落とせない決まりは、誰が見るかを書いたか。
4. 検査は、他人の PR のツリーで回しても安全か。ツリーの中の実行ファイルと設定を信じていないか。
5. 評価の例に、落ちるべき例と、誤って落ちてはいけない例の両方があるか。

## 手順

1. 重なりを調べる。`ls skills` と `skills/secretary/scripts/routing-rules.tsv` で、同じ受け持ちのスキルが無いかを見る。無ければ `skills/<名前>/` を作り、`templates/SKILL.md` を写したうえで、frontmatter の名前と説明文を書く。終わりの印: 足す理由が 1 文で書ける。
2. 評価の例を先に書く。`templates/run.sh` を `evals/run.sh` に写し、正しく使えた例と、決まりを破った例を 3 つ以上、`evals/fixtures/` に置く。終わりの印: 例が 3 つ以上あり、今は落ちる。
3. 決まりを書く。`references/` に、決まり・出どころ・検査の 3 列の表を書く。100 行を超えるなら、頭に「3 行でわかる要約」の引用を置く。終わりの印: 全部の行に出どころがある。
4. 検査を書く。`templates/x_check.py` と `templates/x-check.sh` を `scripts/` に写し、名前の x を検査の名前に変えて、.sh に実行権限を付ける。`find_tool`・`changed_files`・`added_lines`・`run_tool` は書き換えない。終わりの印: `--selftest` が PASS。
5. 雛形と完成例を書く。完成例は、自分の検査と `tools/check-file.sh` を通す形で書く。Bash や Python で書いたファイルには編集の直後の検査が掛からないので、`tools/check-file.sh` を自分で回す。終わりの印: 2 つの検査が PASS。
6. 登録する。`references/authoring-rules.md` の 4 節の 5 か所に足す。終わりの印: 振り分けの試験が全部 PASS。
7. 確かめる。`python3 -I tools/lib/check_skill.py skills/<名前>`、`bash skills/skill-authoring/scripts/skill-author-check.sh`、`bash tools/verify-all.sh --fast` の順に回す。終わりの印: 3 つとも PASS。
8. 添削を受ける。SKILL.md と参考資料だけを editor に渡す。終わりの印: 判定が「出せる」。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 新しいスキル | `skills/<名前>/`（SKILL.md と 5 つのディレクトリ） | 取りまとめ役、依頼者 |
| 登録の追記 | `references/authoring-rules.md` の 4 節の 5 か所 | 振り分けの試験 |
| 検査の結果 | `scripts/skill-author-check.sh` の RESULT の行 | 完了報告の確認コマンドと結果の欄 |

## 禁止

- 評価の例を書かずに、決まりの文書から書き始めること。
- 検査の中で、対象のツリーの実行ファイル（`node_modules/.bin`、`.venv/bin` など）を動かすこと。
- 道具の名前を、そのまま subprocess に渡すこと。名前のままでよいのは git・bash・sh・ps・lsof・ss・env・uname の 8 つだけ。
- 対象のツリーの設定を、危ない形を並べて止める作りで読むこと。許す形の一覧で読む。
- 負例に、semgrep の鍵の式に当たる作り物の鍵を置くこと。鍵の形が要るときは、評価の `run.sh` の中で一時のディレクトリに書く。
- 新しい決まりに合わせて、頼まれていない今のスキルを直すこと。`--all` の結果は報告に書くだけにする。
- 検査を回さずに「完了」と書くこと。承認のない commit・push・Issue と PR の作成。

## 提出前の確認

1. `python3 -I tools/lib/check_skill.py skills/<名前>` が PASS（名前、説明文の字数、行数、7 つの節、5 つのディレクトリ、実行権限）。
2. `bash skills/skill-authoring/scripts/skill-author-check.sh` が PASS（参照、評価、自己試験、道具、引数、作り物、登録）。
3. `bash tools/verify-all.sh --fast` が PASS。
4. 別コンテキストの読み手テストで、判定が「出せる」。
