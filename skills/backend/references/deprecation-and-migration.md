# 廃止と移行の決まり

> **3 行でわかる要約**
> 1. API や機能を消すときと、依存の大きな版を上げるときの決まり 7 つを、出どころと検査つきでまとめた文書です。
> 2. 消す前に呼び手を数え、知らせる・並べて動かす・消すの 3 段に日付を置きます。API の廃止は、応答の見出しでも知らせます。
> 3. 計画は `templates/deprecation-plan.md` で書き、`scripts/deprecation-check.sh <計画>` を通してください。

## 1. 用語

この文書でくり返し使う語を、先にまとめます。英語の語は、規格の名前に合わせてそのまま残しました。

| 用語 | 意味 |
|---|---|
| 廃止（deprecation） | 使うのをやめるよう知らせること。知らせただけでは、振る舞いを変えない（RFC 9745 の 5 節） |
| 消す日（sunset） | 古い道が応答しなくなる見込みの日（RFC 8594） |
| 古い道と新しい道 | 廃止する物と、その代わりの物 |
| 呼び手 | 古い道を使っている画面・ジョブ・社外の相手。数える単位 |
| 並走 | 古い道と新しい道を同じ要求で動かし、結果を比べること |
| 変更の記録（changelog） | 版ごとの変更を、使う人のために並べた文書 |
| 構造化フィールド | HTTP の見出しの値の型を決めた形（RFC 9651）。日付は @ と UNIX の秒で書く |
| 移行の手引き | 古い道から新しい道へ移る手順を、使う人に向けて書いた文書 |

## 2. 決まり

決まりは 7 つで、2 番のほかは `scripts/deprecation-check.sh` が札で落とします。2 番は、代わりが本番で動いているかを計画の文だけでは決められないので、査読役が見ます。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | 消す前に、使っている所を呼び手ごとに数える。数はログか指標から取り、期間と出どころを書く。消すのは、決めた日数のあいだ 0 件が続いてから | agent-skills の deprecation-and-migration（移行の 4 段目と、危ない兆し） | [数えた] |
| 2 | 代わりを先に作り、本番で動かしてから知らせる | 同（廃止の判断と、移行の 1 段目） | 人の確認（査読役） |
| 3 | 廃止は知らせる・並べて動かす・消すの 3 段にし、段ごとに日付を書く。知らせる段で、代わり・消す日・移行の手引きを渡す | 同（知らせて文書にする段）、Keep a Changelog 1.1.0 | [3 段] |
| 4 | API の廃止は、応答の Deprecation と Sunset の見出しでも知らせる。Sunset は Deprecation より前にしない。契約の操作には deprecated の印を付ける | RFC 9745 の 2・4 節、RFC 8594 の 3 節、OpenAPI 3.1 | [ヘッダー]、契約は [契約]（WARN） |
| 5 | 壊す変更は、commit 文の印と変更の記録の両方に書く。知らせる段は Deprecated、消す段は Removed に書く | Conventional Commits 1.0.0 の 11〜13・16 番、Keep a Changelog 1.1.0 | [記録] |
| 6 | 依存の大きな版上げは、1 つの PR に 1 つずつにする。移行の手引きを読み、当たった壊す変更を書いてから上げる | Renovate の既定（大きな版を別の PR に分ける）、取りまとめ役の知識 | [版上げ] |
| 7 | 古い道と新しい道を並べて動かし、結果を比べてから切り替える。比べるあいだ、呼び手には古い道の結果を返す | GitHub の Scientist、agent-skills の strangler の型 | [並走] |

決まり 1 の「0 件になってから消す」は、`references/contract-and-errors.md` の版の行と同じ決まりです。この文書は、数え方と日付の置き方を足しました。

## 3. 3 つの段

3 つの段は、どこで止めても古い道に戻せる順に並べます。日付は知らせる・並べて動かす・消すの順で、知らせる日と消す日は同じにしません。

| 段 | すること | 止めたとき |
|---|---|---|
| 知らせる | 契約に deprecated を付け、応答に見出しを足す。変更の記録の Deprecated と、呼び手への知らせに、代わり・消す日・移行の手引きの場所を書く | 古い道はそのまま動く。振る舞いは変えない |
| 並べて動かす | 呼び手を 1 つずつ新しい道に移す。並走で結果を比べ、機能フラグで切り替える | 移した呼び手は、機能フラグで古い道に戻せる |
| 消す | 消す条件（0 件の日数）を確かめてから、コード・試験・文書・設定・機能フラグを消す | 消したあとは 4xx か 3xx を返す。戻すには前の版をデプロイし直す |

agent-skills は、廃止を強い廃止（期限つき）と勧めの廃止に分けます。この計画の型は、消す日を決める強い廃止のためにあります。勧めの廃止は消す日を置かないので、知らせる段と変更の記録の Deprecated だけを書き、計画の型は使いません。

## 4. 応答の見出し

API の廃止は、文書のほかに、古い道の応答そのものでも知らせます。呼び手のコードが見出しを読めば、人が文書を読み落としても気づけるからです。

```text
Deprecation: @1799971200
Sunset: Fri, 30 Apr 2027 00:00:00 GMT
Link: <https://example.com/docs/order-export-migration>; rel="deprecation"; type="text/html"
```

1 行目の Deprecation は、構造化フィールドの日付です。値は @ と UNIX の秒で、過去の日なら廃止は済み、未来の日なら廃止の予定を表します（RFC 9745 の 2.1 節）。2 行目の Sunset は、HTTP の日付の形で書く消す日です（RFC 8594 の 3 節）。

Sunset の日は、Deprecation の日より前にしてはいけません（RFC 9745 の 4 節）。検査は、計画の Sunset の日が消す段の日と違うときも WARN にします。3 行目の Link は、rel="deprecation" で移行の手引きを指します。

契約（OpenAPI の JSON）では、廃止する操作に "deprecated": true を付け、応答の headers に Sunset と Deprecation を書きます。見出しを書かないときは、操作の説明に消す日（YYYY-MM-DD）を書きます。契約の検査の持ち主は contract-check なので、この検査は [契約] を WARN にだけします。

## 5. 記録の書き方

壊す変更は、commit 文と変更の記録の 2 か所に残します。commit 文は変更を作った人が読み、変更の記録は使う人が読むからです。

| 置き場 | 知らせる段 | 消す段 | 出どころ |
|---|---|---|---|
| commit 文 | 印は付けない（壊さない） | 題の型の後ろに !、本文の終わりに BREAKING CHANGE: の行 | Conventional Commits 1.0.0 |
| 変更の記録 | Unreleased の Deprecated に、消す日と代わり | 消した版の Removed に、消した物と代わり | Keep a Changelog 1.1.0 |

BREAKING CHANGE の印は大文字で書き、BREAKING-CHANGE も同じ意味に扱います（Conventional Commits の 15・16 番）。commit 文の形は、相手のリポジトリの履歴に合わせます。型を使わないリポジトリでは、本文に「壊す変更:」の行を書きます。

## 6. 依存の大きな版上げ

大きな版上げは、1 つの PR に 1 つだけ入れます。2 つを同じ PR で上げると、壊れたときにどちらが原因かを分けられないからです。Renovate も、既定で大きな版の上げを別の PR に分けます。

上げる前に、その依存の移行の手引きを読みます。計画の表には、手引きの場所・読んだ日・当たった壊す変更を書き、当たらなかったときも「無し（読んだ節）」と書きます。

## 7. 並べて動かして比べる

新しい道に切り替える前に、同じ要求で 2 つの道を動かし、結果を比べます。GitHub の Scientist は、古い道の結果を返したまま新しい道も回し、食い違いを記録する作りです。

| 決めること | 決め方 |
|---|---|
| 比べる物 | 呼び手が使う結果。件数とハッシュのように、個人の値を残さずに比べられる形 |
| 期間と割合 | 日数と、新しい道も回す要求の割合 |
| 食い違いの上限 | 切り替えてよい件数。多くは 0 件 |
| 返す結果 | 古い道の結果。新しい道の結果と失敗は、記録にだけ残す |
| 切り替えと戻し方 | 機能フラグで呼び手ごとに切り替え、切れば戻る |

比べる相手が無い廃止もあります。古い道を消すだけで、代わりが別の形をとる場合です。そのときは、計画の節に「並走しない（理由）」と書きます。

## 8. 検査が見ること

`scripts/deprecation-check.sh` は、1 行目が「# 廃止の計画」で始まる .md と、OpenAPI の .json を見ます。templates と fixtures の中は、ディレクトリを渡したときには見ません。

| 札 | 落とす物 | 重さ |
|---|---|---|
| [数えた] | 呼び手の表が無い。数・期間・出どころの欠け。0 件の消す条件の行が無い | FAIL |
| [3 段] | 3 つの段か日付の欠け。日付の順の誤り。移行の手引きの置き場が無い | FAIL |
| [ヘッダー] | Deprecation の値が @ と秒でない。Sunset が HTTP の日付でない。Sunset が Deprecation より前 | FAIL |
| [ヘッダー] | Sunset と消す段の日の違い。Link の rel の欠け。deprecated の印を書いていない | WARN |
| [記録] | 知らせる段の Deprecated、消す段の Removed、消す段の commit 文の印の欠け | FAIL |
| [並走] | 期間・食い違いの上限・戻し方の欠け。比べるあいだに新しい道の結果を返す | FAIL |
| [版上げ] | 手引き・読んだ日・当たった壊す変更の欠け。1 つの PR に 2 つの大きな版上げ | FAIL |
| [穴埋め] | 雛形の〈〉の欄が残っている | FAIL |
| [契約] | deprecated の操作に、応答の Sunset の見出しも、説明の消す日も無い | WARN |

API でない廃止は、知らせ方の節に「API の廃止は無い（理由）」と書けば [ヘッダー] を見ません。版上げの無い計画は「依存の大きな版上げは無い」、比べる相手が無い計画は「並走しない（理由）」と書きます。

## 9. 出典

参照日は、どれも 2026-12-07 です。本文の節の番号は、各文書の本文で確かめました。

| 題名 | 発行元 | URL | 使った所 |
|---|---|---|---|
| RFC 9745 The Deprecation HTTP Response Header Field（2025 年 3 月、標準化の道） | IETF | https://www.rfc-editor.org/rfc/rfc9745.html | 見出しの形、Sunset との順、振る舞いを変えないこと |
| RFC 8594 The Sunset HTTP Header Field（2019 年 5 月、情報の RFC） | IETF | https://www.rfc-editor.org/rfc/rfc8594.html | 消す日の形、消したあとの応答 |
| Keep a Changelog 1.1.0 | Olivier Lacan ほか | https://keepachangelog.com/en/1.1.0/ | Deprecated と Removed、Unreleased の節 |
| Conventional Commits 1.0.0 | Conventional Commits | https://www.conventionalcommits.org/en/v1.0.0/ | BREAKING CHANGE と ! の印 |
| deprecation-and-migration の SKILL.md | addyosmani/agent-skills | https://raw.githubusercontent.com/addyosmani/agent-skills/main/skills/deprecation-and-migration/SKILL.md | 数える、代わりが先、強い廃止と勧めの廃止、strangler |
| Renovate の設定の項目（separateMajorMinor、separateMultipleMajor） | Mend | https://docs.renovatebot.com/configuration-options/ | 大きな版を別の PR に分ける既定 |
| Scientist の README | GitHub | https://github.com/github/scientist | 古い道の結果を返して比べる作り |
| OpenAPI Specification 3.1.0 の Operation Object | OpenAPI Initiative | https://spec.openapis.org/oas/v3.1.0.html | 操作の deprecated の欄（真偽値、既定は false） |

## 10. 確かめていない物

確かめられなかった事実は、次の 3 つです。決まりの値は、確かめた出典の範囲だけで書きました。

- 決まり 6 の「移行の手引きを読んでから上げる」は、規格の出どころを見つけていません。取りまとめ役の知識として置きました。
- OpenAPI 3.1 の deprecated は、操作と引数の欄だけを確かめました。スキーマの欄にあるかは読んでいないので、検査は操作だけを見ます。
- RFC 9651（構造化フィールド）の本文は開いていません。日付の形は、RFC 9745 の 2.1 節と例で確かめました。
