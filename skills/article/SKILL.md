---
name: article
description: note・Qiita・Zenn に投稿する記事の下書きを、材料にある事実だけで書く下地。先に取材メモ（記事に書く事実と出どころの表）を作り、媒体と記事の型（つまずきと解決・解説・手順・作った物の紹介・設計の考察・振り返り・読み物・お知らせ）を選び、雛形から書く。題名は中身を表す 1 文、導入で読み手と得られる物、技術の記事には環境とバージョンを置き、コードは動かした物と実際の出力を載せ、動かしていない物にはそう書く。Qiita と Zenn は front matter つきの Markdown、note は note が持つ書式だけの Markdown で書き、媒体の記法を取り違えない。公開の印は下書きのまま（Zenn は published: false、Qiita は ignorePublish: true と private: true）にし、article-check で欄・タグ・題名・記法・秘密・決まり文句を落とす。tmp/ARTICLE_<日付>_<媒体>_<件名>.md に書いて止まり、投稿は依頼者が行う。Use when drafting, restructuring or checking an article or blog post for note, Qiita or Zenn, turning an investigation, a retrospective or a piece of work into a public article, or proposing titles and tags. Triggers: 記事, 記事を書いて, 記事にして, 技術記事, ブログ, 技術ブログ, Qiita, Zenn, note, 投稿する文, 下書き, ライター, アドベントカレンダー, 題名の案, article-check.
---

# article — 公開する記事を、材料にある事実だけで書く

## いつ使うか

依頼者が note・Qiita・Zenn に出す記事の下書きを書くときと、書いた下書きを直すときに使う。調査報告書や振り返り、作業の記録を、外に出せる読み物にするときもこれである。社内の読み手が使う文書は documents、相手の質問への返信は reply が受け持つ。

## 先に読むもの

- `references/article-rules.md`（3 媒体に共通の決まり 9 つ、部品ごとの書き方、取材メモ、検査の 17 項目と人が見る物、読み手テストの問い 5 つ、置き場と写し方）。
- `references/article-types.md`（記事の型 8 つの骨組みと、型と媒体の組み合わせ）。
- 媒体の参考資料: `references/qiita.md`、`references/zenn.md`、`references/note.md`（記法、欄、上限、規約と生成 AI、写し方）。
- 雛形: `templates/<媒体>-<型>.md` の記事の雛形 12 本と、取材メモの `templates/article-notes.md`。
- 完成例: `examples/qiita-troubleshooting.markdown`、`examples/zenn-explainer.markdown`、`examples/note-retrospective.markdown` と、取材メモの `examples/qiita-article-notes.md`。

## 判断の観点

1. 書く事実の全部に、取材メモの出どころの行があるか。無い体験・数字・感想を足していないか。
2. 誰が読み、読み終えて何が分かるか（何ができるか）を、導入の 2 段落で言えるか。
3. 媒体の決まりの内か。宣伝が主になっていないか。依頼で書く記事なら、頼んだ主体を書いたか。
4. 公開の印は下書きのままか。秘密（鍵、ホームのパス、社内のホスト名、メールアドレス）が混ざっていないか。
5. 確かめた事実と推測を分けたか。動かしていないコードを、動いたように書いていないか。

## 手順

1. 取材メモを作る。`templates/article-notes.md` を `tmp/flow/<件名>/article-notes.md` に写す。材料（依頼の文・作業の記録・依頼者が指したファイル・実行の結果）から、記事に書く事実を 1 行ずつ並べる。足りない事実は依頼者に聞く（3 つまで、仮の答えを添える）。終わりの印: 全部の行に出どころと確かめ方がある。
2. 媒体と型を選ぶ。`references/article-types.md` の 1 節の表と 2 節の選び方で、媒体と型を 1 つずつ決め、取材メモの「記事の形」に書く。媒体の名前が無い依頼は、型から勧めを 1 つ選ぶ。Qiita と Zenn がどちらも ◎ なら、依頼者が前に使った媒体を聞き、無ければ Qiita を勧める。終わりの印: 媒体と型と読み手が 1 行ずつ書ける。
3. 雛形を写す。`templates/<媒体>-<型>.md` を `tmp/ARTICLE_<日付>_<媒体>_<件名>.md` に写す。`<日付>` は 20261208 の形、`<媒体>` は qiita・zenn・note の小文字にする。その組の雛形が無ければ、同じ型でほかの媒体に置いた雛形を写し、欄と記法を替えて、返答にそう書く。終わりの印: 頭の欄（front matter。記事の頭の `---` で囲んだ欄）が媒体の形で、Qiita と Zenn の公開の印が下書きの側にある。note は題名とハッシュタグの欄がある。
4. 書く。雛形の節を、取材メモの事実だけで埋める。埋められない節は節ごと消し、雛形に無い節は、取材メモに事実があるときだけ足す。段落は 2〜4 文で、段落の中で改行しない。題名の案を 3 つ出し、1 つを選ぶ。終わりの印: 本文と頭の欄に、山括弧の印が 1 つも残っていない。
5. コードを動かす。記事に載せるコードを手元で動かし、実際の出力を写す。環境とバージョンを表にする（note では箇条書きにする）。動かせないコードは載せないか、「動かしていない」と本文に書く。終わりの印: コードごとに、取材メモに確かめ方の行がある。
6. 検査を通す。`bash skills/article/scripts/article-check.sh --type <型> --notes <取材メモ> <下書き>`（移した先では `tmp/skills/article/scripts/article-check.sh`）。型は雛形の名前の後ろの語（troubleshooting など）で渡す。取材メモには `bash tools/check-file.sh <取材メモ>`（移した先では `tmp/tools/check-file.sh`）も回す。書いた役は続けて、下書きの数字・コマンド・名前を取材メモの行と照らす。行の無い事実は、行を足すか消す。WARN は直すか、残す理由を返答に書く。終わりの印: どれも `RESULT: PASS`。
7. 読み手テストを受ける。添削役に下書きだけを渡し、`references/article-rules.md` の 4 節の問い 5 つに答えさせる。添削役は、My-Lab では editor、移した先では `tmp/.company/rules/writing.md` の 5 節の渡し先である。取材メモは渡さない。「出せない」なら指摘を直し、6 から回し直す。終わりの印: 判定が「出せる」。
8. 報告して止まる。下書きと取材メモのパス、写す先と依頼者が変える欄（`references/article-rules.md` の 5 節）、確かめていない点を返答に書く。終わりの印: 投稿・`git push`・Qiita CLI と Zenn CLI（投稿の道具）の実行をしていない。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 記事の下書き | `tmp/ARTICLE_<日付>_<媒体>_<件名>.md` | 依頼者が読み、媒体へ写して公開の印を変え、投稿する |
| 取材メモ | `tmp/flow/<件名>/article-notes.md` | 書いた役が下書きとの照合に使う。外には出さない |
| 返答 | チャット | パス、写し方、確かめていない点。2 つの媒体に出すなら、下書きを媒体ごとに 1 本ずつ書き、取材メモは 1 本のまま記事の形に媒体ごとの行を足す |

## 禁止

- 材料に無い体験・数字・感想を書くこと。「やってみた」を作り話にすること。
- 公開の印を立てること。依頼者に頼まれても AI は変えず、変える行を返答で示す。
- 記事の投稿、`git push`、Qiita CLI と Zenn CLI の実行、媒体の API を呼ぶこと。
- 他人の記事の文とコードを写すこと。引用は出どころを書いた引用ブロックだけにする。
- 秘密と、書き手やほかの人の名前・勤め先・メールアドレスを、AI が足すこと。
- 頼まれていないのに「AI の支援で書いた」の一文を入れること。入れるかは依頼者が決める。
- 依頼者の過去の記事を、一式の外から読むこと。

## 提出前の確認

1. `bash skills/article/scripts/article-check.sh --type <型> --notes <取材メモ> <下書き>` が PASS（記事の 17 項目、文体、文の運び）。
2. `bash tools/check-file.sh <取材メモ>` が PASS。
3. 書いた役の照合で、取材メモに行の無い事実が 0。
4. 添削役の読み手テストで、判定が「出せる」。
