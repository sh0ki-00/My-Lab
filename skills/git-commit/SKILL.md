---
name: git-commit
description: 変更を目的ごとの commit に切り、commit 文を相手のリポジトリの履歴の形で書き、履歴を壊さずに操作する。1 つの commit に 1 つの目的を入れて検証が通る状態で切り、題は 1 行で何をしたかを、本文は空行のあとになぜを書く。題の形は直近 20 個の題に合わせ（型つきが半分を超えれば Conventional Commits 1.0.0、ほかは文）、型つきでは壊す変更を題の ! か BREAKING CHANGE: で示す。push した履歴は書き換えず、取り消しは git revert で行い、コンフリクトは両方の意図を読んで解き、秘密のファイルと tmp/ を入れない。commit-check が commit 文と git add 済みの入れる物を見て、題・形・壊す変更・入れる物・行数を落とす。語の言い換えと履歴の書き換えは hooks が止める。PR 文は git-pr が受け持つ。Use when writing a commit message, splitting changes into commits, choosing between rebase, merge, revert and cherry-pick, resolving merge conflicts, or checking staged files before committing. Triggers: commit 文, コミットメッセージ, commit を分け, コミットを分け, commit の切り方, リベース, コンフリクト, revert, 取り消し, cherry-pick, Conventional Commits, BREAKING CHANGE, commit-check.
---

# git-commit — 1 つずつ戻せて、履歴だけで読める commit にする

git の名前が付くスキルは Issue・PR・レビューの 3 つで、commit を受け持つ物が無かった。このリポジトリの commit は 123 個（マージを除くと 75 個）あり、目的の混ざった commit は 1 つだけ戻せない。このスキルは、commit の切り方と文の形と履歴の操作を決め、commit の前に検査で確かめる。

## いつ使うか

commit 文を書くとき、変更を commit に分けるとき、承認の伺いの前に入れる物を見るときに使う。リベース・マージ・revert・cherry-pick を選ぶときと、コンフリクトを解くときも同じである。PR 文は git-pr、他人の PR のレビュー文は git-review が受け持つ。

## 先に読むもの

- `references/commit-rules.md`（決まり 9 個、題の形の決め方、Conventional Commits の事実）。commit-check の札と、hooks との受け持ちもここにある。
- `references/history-ops.md`（commit の切り方の 5 段、履歴の操作の選び方、コンフリクトの解き方）。取り消しと持ち込み、git-pr と git-review との受け持ちもここにある。
- `templates/commit-message.txt`（文の形）、`templates/commit-message-typed.txt`（型つき）、`templates/commit-plan.md`（承認を伺う切り方の表）。
- `examples/commit-example.md`（注文の一覧の直しと作りの変更を 2 つに切った例）と、その commit 文の `examples/commit-msg-sentence.txt` と `examples/commit-msg-typed.txt`。

## 判断の観点

1. 1 つだけ戻せるか。この commit を revert したとき、ほかの目的の変更まで消えないか。
2. 題の形が、相手のリポジトリの直近 20 個の題と同じか。自分の慣れた形を持ち込んでいないか。
3. 使う側が直す必要のある変更か。型つきの履歴なら、`!` か `BREAKING CHANGE:` で示したか。
4. その操作は push した履歴を書き換えないか。書き換えるなら、新しい commit で足す道に替える。
5. 入れる物に、`tmp/` の下のファイルと、秘密の入るファイルが混ざっていないか。

## 手順

1. 受け持ちを分ける。このスキルで書くのは、commit 文と commit の切り方だけである。PR 文は git-pr、他人の PR のレビュー文は git-review で書く。PR の題は型つきでも、commit の題には写さない。終わりの印: 書く物が commit 文だけになっている。
2. 題の形を決める。`bash skills/git-commit/scripts/commit-check.sh` を回し、INFO [形] の行を読む。履歴が無ければ、依頼者に形を伺い、`--form` で渡す。終わりの印: 形が 1 つに決まる。
3. 変更を目的ごとの組に分ける。`references/history-ops.md` の 2 節の 5 段で、整理・直し・機能を別の組にする。終わりの印: 全部のファイルが、どれか 1 つの組に入る。
4. 先の組だけを `git add <ファイル>` で入れ、検証を回す。終わりの印: 検証が PASS。
5. commit 文を、型に合う雛形から写して書く。題は 1 行で何をしたか、本文は空行のあとになぜを書く。終わりの印: 〈〉が 1 つも残らない。
6. `bash skills/git-commit/scripts/commit-check.sh --message <文のファイル>` を回す。終わりの印: `RESULT: PASS commit-check`。WARN は直すか、理由を切り方の表に書く。
7. 組が 2 つ以上なら `templates/commit-plan.md` で切り方の表を書き、承認を伺う。終わりの印: 承認の言葉がある。
8. 承認のあとに commit を打つ。次の組は 4 段に戻る。push・リベース・コンフリクトの解消・revert は `references/history-ops.md` の 3〜5 節で道を選び、hooks の確認を受ける。終わりの印: 組の数だけ commit がある。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| commit 文 | 一時のファイル（作業の置き場の外） | 承認のあとの git commit |
| 切り方の表（組が 2 つ以上のとき） | `tmp/flow/<件名>/commit-plan.md` | 取りまとめ役、依頼者 |
| commit-check の RESULT の行 | 切り方の表と完了報告 | 取りまとめ役 |

## 禁止

- 2 つ以上の目的を 1 つの commit に入れること。整理と振る舞いの変更を混ぜること。
- 相手の履歴と違う題の形を持ち込むこと。PR の題の型を、文の形の履歴の commit に写すこと。
- push した履歴を、リベースや amend で書き換えること。直しは新しい commit で足す。
- `--ours`・`--theirs`・`-X ours` で、片方の変更を丸ごと捨てること。
- `tmp/` の下のファイルと、.env・鍵・資格情報のファイルを入れること。
- 検査を回さずに「完了」と書くこと。承認のない commit・push・Issue と PR の作成。

## 提出前の確認

1. `bash skills/git-commit/scripts/commit-check.sh --message <文のファイル>` が PASS（題、形、壊す変更、入れる物）。
2. [行数] の WARN があれば、目的が 1 つだと言える理由を書いた。
3. 組ごとに検証が PASS し、組の数と題を承認の伺いに並べた。
