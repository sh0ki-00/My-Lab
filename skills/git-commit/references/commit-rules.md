# commit 文と入れる物の決まり

> **3 行でわかる要約**
> 1. commit の決まり 9 個と、その出どころと検査をまとめた文書です。
> 2. 題の形は相手のリポジトリの直近 20 個の題に合わせ、型つきなら Conventional Commits 1.0.0 に従います。
> 3. 語の言い換え、履歴の書き換え、片側を捨てる解消の 3 つは、hooks（命令の直前に走る守り）が止めます。commit-check では見ません。

## 1. 用語

この文書でくり返し使う語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| 題 | commit 文の 1 行目。git は最初の空行までを題として扱う |
| 本文 | 題のあとの空行に続く行。なぜ変えたかを書く |
| 署名の行 | 本文の後ろに置く `Refs: #12` や `Co-Authored-By:` の形の行。Conventional Commits では footer（末尾の行）と呼ぶ |
| 型つきの題 | `feat: 説明` や `fix(orders): 説明` のように、型と説明を「: 」でつないだ題 |
| 文の題 | 型を付けず、何をしたかを 1 文で書いた題。このリポジトリの形 |
| 壊す変更 | 使う側が直さないと動かなくなる変更。Conventional Commits の BREAKING CHANGE |
| 入れる物 | git add 済みで、次の commit に入るファイル。`git diff --cached` で見える |

## 2. 決まり

決まりは 9 個で、5〜7 は hooks が今も止めています。commit-check は残りの 1〜4 と 9 を見て、1 は行数の WARN だけにしました。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | 1 つの commit に 1 つの目的を入れる。検証が通る状態で切る | DORA の報告の要約（小さな単位）、git-pr の 400 行 | 人の確認。commit-check の [行数] は WARN だけ |
| 2 | 題は 1 行で、何をしたかを書く。本文は空行のあとに置き、なぜを書く | Conventional Commits の 5 番と 6 番、git の文書 | commit-check の [題] |
| 3 | 題の形は、相手のリポジトリの直近 20 個の題に合わせる | documents の「相手の形を正本にする」 | commit-check の [形] |
| 4 | 型つきの履歴では、壊す変更を題の `!` か `BREAKING CHANGE:` の行で示す | Conventional Commits の 11〜13 番と 15・16 番 | commit-check の [壊す変更] |
| 5 | commit 文に、git の語の言い換えを書かない | `tools/ja-terms.txt` | hooks（今ある。拒否） |
| 6 | push した履歴を書き換えない。直しは新しい commit で足す | git の文書（rebase の注意） | hooks（今ある。確認） |
| 7 | コンフリクトは両方の意図を読んで解く。片方を丸ごと捨てる指定を使わない | 今の守り | hooks（今ある。確認） |
| 8 | 取り消しは、打ち消しの commit（git revert）で行う | git の文書（revert） | 人の確認 |
| 9 | 秘密のファイルと `tmp/` を commit に入れない | `.gitignore` の注釈、AGENTS.md の置き場の表 | commit-check の [入れる物] |

6〜8 の手順は `history-ops.md` にあります。hooks は push・rebase・`--ours` などの命令が打たれた所で止めるので、手順の文書は止まる前に選ぶ道を書きます。

## 3. 題の形の決め方

形は、`git log -20 --no-merges --format=%s` の題のうち、型つきが半分を超えるかで決めます。超えれば型つき、超えなければ文の形です。マージの題と、git が作る題（`Revert "…"`、`fixup! …`）は数えません。

| 場面 | 形の決め方 |
|---|---|
| 履歴がある | 直近 20 個の題から決め、INFO の行に数を出す |
| 履歴が無い | 形は見ずに INFO を出す。`--form typed` か `--form sentence` で渡す |
| このリポジトリ | 直近 20 個のうち型つきは 0 個なので、文の形 |

このリポジトリの題は、日本語の 1 文です。本文は「- 」で始まる箇条書きで、末尾に Co-Authored-By の行を置きます。PR の題だけは、git-pr の決まりで型つきにします。

## 4. Conventional Commits 1.0.0 の事実

型つきの履歴で使う事実を、仕様の番号と並べました。本文は 2026-12-07 に開いて確かめました。

| 番号 | 仕様の中身 | commit-check での扱い |
|---|---|---|
| 1 | 型、省ける範囲、省ける `!`、必ず要る「: 」の順で始める | [形] の型つきの式 |
| 2・3 | 機能を足すときは feat、不具合を直すときは fix を使う | 人の確認 |
| 5 | 説明は「: 」の直後に置く短い要約 | [題] |
| 6 | 長い本文は、説明のあとに空行を 1 つ置いてから書く | [題] の 2 行目 |
| 8・9 | 末尾の行は `語: 値` か `語 #値` の形。語の中の空白は `-` にする | 署名の行の見分け |
| 11〜13 | 壊す変更は、題の `!`（「:」の直前）か、末尾の `BREAKING CHANGE: 説明` で示す | [壊す変更] |
| 14 | feat と fix のほかの型も使ってよい | 一覧に無い型は WARN |
| 15・16 | 大文字と小文字を区別しない。ただし BREAKING CHANGE は大文字で、BREAKING-CHANGE も同じ意味 | 小文字の書き方は FAIL |

git の文書は、題を 50 字以内の短い 1 行にし、空行のあとに詳しい説明を書くよう勧めています。この 50 字は英字の目安なので、commit-check は git-pr の題と同じ 60 字で WARN にしました。

## 5. commit-check の札

札は 5 つで、FAIL は直してから commit し、WARN は直すか理由を報告に書きます。commit 文は git と同じく、# で始まる行と切り取りの線から下を消してから読みます。

| 札 | 見る物 | 重さ |
|---|---|---|
| [題] | 題が無い、2 行目が空でない、「修正」「wip」だけの題、72 字を超える題 | FAIL |
| [題] | 60 字を超える題、末尾の句点、本文が無い | WARN |
| [形] | 履歴が文なのに型つき、履歴が型つきなのに文 | FAIL |
| [形] | よく使う 11 の型（feat・fix・docs・style・refactor・perf・test・build・ci・chore・revert）に無い型 | WARN |
| [壊す変更] | `!` が「:」の直前に無い、BREAKING CHANGE が小文字か形違い | FAIL |
| [壊す変更] | 型つきの履歴で「互換を壊す」「breaking」と読めるのに、印が無い | WARN |
| [入れる物] | `tmp/` の下、.env（.env.example などの見本を除く）、鍵と証明書、SSH の秘密鍵、資格情報、Terraform の状態ファイル、手元だけの設定 | FAIL |
| [入れる物] | .npmrc と .pypirc、.tfvars | WARN |
| [行数] | 足した行が 400 を超える commit | WARN |

範囲は 3 つあります。既定は入れる物で、`--base <ブランチ>` は分岐点から HEAD までの commit を 1 つずつ数えます。`--all` は git に入っている全部のファイルを [入れる物] で数えるだけです。

## 6. hooks との受け持ち

hooks は命令が打たれた所で止め、commit-check は commit の前に文とファイルを見ます。同じ物を 2 か所で見ないよう、次のように分けました。

| 見る物 | hooks（今ある） | commit-check |
|---|---|---|
| commit 文の git の語の言い換え | 拒否（`tools/ja-terms.txt` の表） | 見ない |
| commit と push | 確認（承認 2） | 見ない |
| rebase・履歴の書き換え・reset --hard | 確認 | 見ない |
| `--ours`・`--theirs`・`-X ours` | 確認 | 見ない |
| 題の 1 行・形・壊す変更 | 見ない | 見る |
| 入れるファイルと行数 | 見ない | 見る |

## 7. 検査で見えないこと

1 つの commit に目的が 1 つかは、行数では分かりません。決まり 1 は人が見ます。短い差分に 2 つの目的が混ざる場合も、長い差分で目的が 1 つの場合もあるからです。

- 壊す変更かどうかは、文の語から推すだけです。差分の中身は読みません。
- 秘密の中身（ファイルの中の鍵）は見ません。`tools/verify-all.sh --full` の gitleaks（リポジトリの中の鍵を探す道具）が見ます。
- 型の選び方（feat か fix か）が中身と合うかは、人が見ます。

## 8. 出典

参照日は、どれも 2026-12-07 です。

| 番号 | 題名 | 発行元 | URL か場所 |
|---|---|---|---|
| 1 | Conventional Commits 1.0.0 | Conventional Commits | https://www.conventionalcommits.org/en/v1.0.0/ |
| 2 | git-commit の文書（--cleanup と DISCUSSION の節） | Git | https://git-scm.com/docs/git-commit |
| 3 | git-revert の文書 | Git | https://git-scm.com/docs/git-revert |
| 4 | git-rebase の文書（RECOVERING FROM UPSTREAM REBASE の節） | Git | https://git-scm.com/docs/git-rebase |
| 5 | git-cherry-pick の文書（-x の節） | Git | https://git-scm.com/docs/git-cherry-pick |
| 6 | 調査報告書の付録 11-3 と 6-2 節 | このリポジトリ | `tmp/flow/skills-next-2/investigation.md` |

## 9. 確かめていない物

DORA の 2025 年の報告は、調査の段で検索の要約だけを読み、本文は開いていません。決まり 1 の出どころとしては弱いので、git-pr の 400 行の決めを並べて置きました。72 字の上限は社内の決めで、外の出どころはありません。
