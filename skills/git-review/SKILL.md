---
name: git-review
description: 他人の PR をレビューし、投稿者が 1 回読めば何をなぜどう直すかが分かるレビュー文を書く。差分より先に PR の本文と紐づく Issue（コメントも）を読み、Issue の完了の条件を C-1 から番号で並べ、理想と今の流れを並べた mermaid の図を描き、条件ごとに満たす・満たさない・確かめられないを付ける。指摘は満たさない条件から作り、重さ（必須・提案・細部・質問）ごとに場所（ファイルと行）・起きること・理由・直し方・確かめ方を書く。判定は変更を求める・承認・質問だけの 3 つ。7 つの節（3 行の要約、読んだ物、この PR がしようとしていること、理想の姿と今の実装、直してほしい所、よかった所、確かめたこと）の欠けを review-check で落とす。tmp/REVIEW_<番号>.md に書いて止まり、PR への投稿は承認を得てから行う。自分の PR 文を書くときは git-pr を使う。Use when reviewing someone else's pull request, writing code review comments, or checking whether a PR meets its linked issue. Triggers: レビューして, PR をレビュー, PR を見て, コードレビュー, レビュー文, プルリクのレビュー, 指摘して, review this PR, code review.
---

# git-review — Issue まで読み、理想と今の差から直す所を図つきで書く

## いつ使うか

他人の PR（差分を取り込んでもらう依頼）を読み、レビューするときに使う。PR がその Issue（課題の票）を満たしているかを確かめる場面も同じである。自分の PR 文を書くときは `git-pr`、設計の文書の査読は `reviewer` を使う。

## 先に読むもの

- `references/review-form.md`（読む順、7 つの節、指摘の重さ、判定、検査が落とす物、出典）。
- `templates/review-template.md`（雛形）と `examples/review-example.md`（完成例。CSV の書き出しの PR を、Issue の 4 つの条件で読んだレビュー文）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。
- `skills/coding/references/coding-rules.md` の 4 節（機械で測れない直交と表明の観点）。

## 判断の観点

1. 投稿者の目的を、Issue の言葉で言い直せたか。言い直せないうちは、差分の良し悪しを書かない。
2. 指摘のどれもが、完了の条件か、条件の外の安全と性能の穴に結び付いているか。条件の外の指摘は、当たる条件の欄に「Issue の条件の外（安全）」のように書く。好みだけの指摘は細部にする。
3. 確かめていない物を、確かめた物と分けたか。確かめていない条件を「満たす」にしない。
4. 直し方が具体的か。場所はファイルと行、起きることは入力と結果、直し方はコードの例か変える方向で書く。直すのは投稿者なので、全部を書き直したコードは置かない。
5. 投稿者が次に何をすればよいか、レビュー文だけで分かるか。
6. 直交と表明。1 つの変更が触る部品は目的に要る物だけか。起こりえない前提を assert や never で書いたか。

## 手順

1. PR の本文を読む。`gh pr view <番号>` で本文と紐づく Issue の番号を取る。差分はまだ読まない。終わりの印: 目的を 1 文で言え、Issue の番号が分かった。
2. 紐づく Issue を読む。複数あれば全部を、`gh issue view <番号> --comments` でコメントまで読み、背景・完了の条件・やらないことを取る。Issue が無ければ「紐づく Issue 無し」と書き、PR の本文から目的を推し量って推測だと書き、投稿者への問いを置く。
3. 差分と周りのコードを読む。`gh pr diff <番号>` の主な部分を読み、差分が呼ぶ関数と、同じことをしている既存のコードを開く。そのあと差分の残りを読み、`gh pr checks <番号>` で CI（自動のテストとビルド）の結果を見る。
   - PR のブランチを手元に取り（`gh pr checkout <番号>`）、向き先のブランチを基点に `bash skills/coding/scripts/code-check.sh --base <向き先>` と `bash skills/tdd/scripts/tdd-check.sh --base <向き先>` を回す。FAIL は、当たる条件の欄に「Issue の条件の外（書き方）」と書いて指摘にする。
   - 差分に `.sql` があれば `bash skills/backend/scripts/sql-check.sh <.sql>` を回し、CREATE TABLE（表を作る文）があれば `bash skills/backend/scripts/schema-check.sh <.sql>` も回す。出た FAIL と WARN を指摘の材料にし、直し方の例は `skills/sql/SKILL.md` から引く。
   - 差分が暗号を使うなら（ハッシュ、暗号化、署名、乱数、TLS の設定、JWT）、PR のブランチで `skills/crypto/scripts/crypto-check.sh --base <PR の向き先>` を回す。FAIL の行は、場所と決まりをそのまま指摘に写す。
4. `templates/review-template.md` を `tmp/REVIEW_<番号>.md` に写し、目的と完了の条件を書く。条件は Issue をまたいで C-1 から通しで振る。
5. 理想と今の流れの図を描き、図の読み方を 1 文書く。終わりの印: どの条件にも、満たす・満たさない・確かめられないの 1 つが付いた。
6. 直してほしい所を重い順に書き、よかった所と確かめたことを書く。終わりの印: 満たさない条件ごとに、当たる条件がその番号の必須の指摘がある。
7. 判定を書く。必須があれば「変更を求める」。必須が無く、答えを待つ質問か確かめられない条件があれば「質問だけ」。どちらも無ければ「承認」。
8. 検査を通す。`scripts/review-check.sh <ファイル>` と `tools/check-file.sh <ファイル>`（他のプロジェクトでは `tmp/tools/check-file.sh`）。終わりの印: どちらも `RESULT: PASS`。
9. ファイルのパスを報告して止まる。PR への投稿（`gh pr review`、`gh pr comment`）は承認を得てから行う。hooks（コマンドの直前に走る検査）が確認で止める。

PR の差分に .ts か .tsx があれば、手順 3 で `bash skills/typescript/scripts/ts-check.sh --base <PR の向き先のブランチ> <ディレクトリ>` を、PR のブランチを取り出した作業ツリーで回す。FAIL の行は、指摘の場所と直し方に使う。

PR の差分に .py があれば、同じ手順 3 で `bash skills/python/scripts/py-check.sh --base <PR の向き先のブランチ> <ディレクトリ>` を、同じ作業ツリーで回す。FAIL の行の使い方も同じである。

## コメントの制約

差分のコメントと TSDoc（TypeScript の関数に付ける説明のコメント）には、今のコードの中身と理由だけを置く。予定・番号・経緯は、コードが変わっても書き直されず、やがて嘘になる。古いコメントは、人も AI も本当のことだと読んで迷う。次の項目に当たる行は、提案の重さで指摘する。

書かないもの:

- [ ] 今後の予定（「今後〜する」「将来は〜」「〜予定」）
- [ ] 期限や予定の付いた TODO と FIXME。持ち主は `TODO(sato):` の形で名前だけを付ける
- [ ] Issue と PR の番号（`#123`）と URL
- [ ] `@see` で Issue・PR・チケットを指すリンク
- [ ] 直した経緯（「以前は〜だった」「〜のため変更した」「暫定で」）

書くもの:

- [ ] その関数や行が何をするか（入力と結果）
- [ ] なぜその書き方にしたか（外した書き方と、外した理由）
- [ ] 外部の仕様に由来する挙動は、仕様の名前と節で指す。「今の」「最新の」と書かず、仕様が変わらない限り古くならない形にする

残すか迷う文は、commit 文の本文か PR 本文へ移す。経緯と番号は履歴に残り、読む人は `git blame` から辿れる。

悪い例（番号と URL は架空）:

```ts
/**
 * 429 のときに待ってから送り直す。
 * 以前は固定で 1 秒待っていたが、#123 で Retry-After を読むよう変更した。
 * TODO: 来月、待つ時間を指数で延ばす予定。
 * @see https://git.example.com/team/app/pull/123
 */
export async function fetchWithRetry(url: string): Promise<Response> {
```

良い例:

```ts
/**
 * 429 を受けたら、Retry-After の秒数だけ待って 1 回だけ送り直す。
 * Retry-After は秒数と日時の 2 つの形を取る（RFC 9110 の 10.2.3 節）。
 * 日時の形も読む。秒数だけを読むと、日時の応答で待たずに送り直すため。
 */
export async function fetchWithRetry(url: string): Promise<Response> {
```

検査の案では、向き先との差分の足した行からコメントの行だけを拾い、書かないものの形を探す。

```bash
git diff -U0 <向き先>... -- '*.ts' '*.tsx' '*.js' '*.jsx' '*.py' '*.sh' \
  | /usr/bin/grep -E '^\+[^+]' \
  | /usr/bin/grep -E '^\+[[:space:]]*(//|/\*|\*|#)|[[:space:]](//|#)[[:space:]]' \
  | /usr/bin/grep -E '#[0-9]+\b|https?://[^[:space:]]*/(issues|pull|merge_requests)/[0-9]+|@see|今後|将来|あとで|予定|以前は|変更した|修正した|暫定'
```

出た行は、書かないもののどれに当たるかを人が読んで決める。`\b` があるので、色の `#123abc` は拾わない。行の途中の `/* */` は拾い漏れる。逆に、文字列の中の空白で挟んだ `#` と `//` は、コメントと見て拾うことがある。この案が定着したら、code-check に [コメントの経緯] の決まりとして足す。足した直後の判定は WARN にとどめる。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| レビュー文 | `tmp/REVIEW_<番号>.md` | 取りまとめ役が検査し、依頼者に出す。依頼者の承認のあとで PR へ投稿する |
| 投稿者への問い（Issue が無いとき） | レビュー文の「この PR がしようとしていること」 | 投稿者 |

投稿は、承認のあとで `gh pr review <番号> --request-changes --body-file tmp/REVIEW_<番号>.md` のように行う。判定が承認なら `--approve`、質問だけなら `--comment` にし、mermaid（文字で書く図）は GitHub がそのまま描く。

## 禁止

- 差分だけを読んで書くこと。紐づく Issue を読まずに、目的を決めること。
- 確かめていない条件を「満たす」にすること。実行していない検証を「確かめた」と書くこと。
- 場所の無い指摘、理由の無い必須の指摘、「〜かもしれません」だけの指摘。
- 必須があるのに「承認」にすること。確かめられない条件を残して「承認」にすること。
- 承認なしに `gh pr review`・`gh pr comment` で投稿すること。ファイルに書いて止まる。

## 提出前の確認

1. `bash skills/git-review/scripts/review-check.sh <ファイル>` が PASS（要約、7 つの節、Issue、完了の条件、図、指摘、判定、確かめたこと）。
2. `bash tools/check-file.sh <ファイル>` が PASS（文体、資料の型、図）。
3. 3 行の要約の件数（必須・提案・細部・質問）と満たさない条件の数が、本文の指摘と判定の表の数と一致する。
4. PR の差分に回した code-check と tdd-check の最後の行を、確かめたことの節に書いた。
