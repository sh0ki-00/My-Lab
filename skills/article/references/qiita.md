# Qiita の書き方（記法・欄・上限・規約）

> **3 行でわかる要約**
> 1. Qiita に出す記事の下書きを、Qiita CLI の形の Markdown で書くための参考資料です。
> 2. 下書きは `ignorePublish: true` と `private: true` のまま渡し、囲みは `:::note`、折りたたみは `<details>` で書きます。
> 3. 数字の全部の行に出どころがあり、参照日は 2026-12-08 です。数字を変えるときは、`article-rules.md` の 4 節の表の、同じ行も直します。

## 用語

この文書に出る Qiita の語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| Qiita CLI | 手元の Markdown のファイルを Qiita に投稿する公式の道具。記事は `<記事のリポジトリ>/public/` に置く |
| 限定共有 | URL を知る人だけが読める公開の形。`private: true` で出る |
| ignorePublish | `true` にすると、Qiita CLI の `publish` の対象から外れる欄 |
| GFM | GitHub の Markdown の方言。Qiita の記法の土台 |

## 1. ファイルと欄

下書きは Qiita CLI の雛形の 8 欄を持つ Markdown のファイルで、依頼者が記事のリポジトリの `public/<名前>.md` に写します。投稿キャンペーンの 2 欄は無くても通ります。

| 欄 | 下書きの値 | 意味 | 出どころ |
|---|---|---|---|
| `title` | 題名 | 記事の題名 | 出典 1 |
| `tags` | 1〜5 個の配列 | タグ。書いた順に出る | 出典 1・4 |
| `private` | `true` | 限定共有にする。公開するとき依頼者が `false` にする | 出典 1・6 |
| `updated_at` | `''` | 投稿すると更新日時に変わる | 出典 1 |
| `id` | `null` | 投稿すると記事の番号に変わる | 出典 1 |
| `organization_url_name` | `null` | 結びつける組織 | 出典 1 |
| `slide` | `false` | スライドの形にするか | 出典 1 |
| `ignorePublish` | `true` | `publish` の対象から外す。投稿するとき依頼者が `false` にする | 出典 1 |

## 2. 記法

記法は GFM に沿い、Qiita だけの書き方が次の表のとおり足されています。Zenn の `:::message`・`:::details`・`@[card]` は使えません。

| 書きたい物 | 書き方 | 出どころ |
|---|---|---|
| 補足の囲み | `:::note info`・`:::note warn`・`:::note alert` の行で始め、`:::` で閉じる | 出典 2 |
| 折りたたみ | `<details><summary>題</summary>` のあとに空行、本文、`</details>` | 出典 2 |
| コードのファイル名 | ` ```ruby:qiita.rb ` のように、言語のあとに `:` とファイル名 | 出典 2 |
| 差分の色付け | ` ```diff_ruby ` のように、言語の前に `diff_` | 出典 2 |
| 数式 | ` ```math ` の囲み。行の中は `` $`x^2`$ `` を勧める | 出典 2 |
| 脚注 | `本文[^1]` と `[^1]: 中身` | 出典 2 |
| 図 | ` ```mermaid `。1 ブロック 2000 字まで | 出典 2 |
| 画像の大きさ | `<img width="50" src="画像の URL">` | 出典 2 |
| 埋め込み | URL だけの行を、前後の空行で挟む。サービスにより `iframe` や `script` を貼る | 出典 3 |
| 段落の中の改行 | そのまま改行として出る（`HARDBREAKS`）。段落の中で改行しない | 出典 5 |

## 3. 上限の数字

上限のうち検査が FAIL にするのは、タグの数と字と、Mermaid（文字で図を書く記法）の 2000 字です。題名と本文の字数の上限は公式のページに見つからず、題名は 60 字を目安の WARN にします。

| 項目 | 数字と決まり | 出どころ |
|---|---|---|
| タグの数 | 1〜5 個 | 出典 4 |
| タグの字 | `/` と空白は使えない。大文字と小文字だけが違うタグは 1 つにまとめられる | 出典 4 |
| 画像 | 1 枚 10MB、月に 100MB まで | 出典 7 |
| 下書き（画面） | 50 件まで | 出典 6 |
| 題名と本文の字数 | 確かめられなかった。検査は題名 60 字を目安の WARN にする | 7 節 |

## 4. 規約と生成 AI

規約とガイドラインの要点は次のとおりで、AI を使って書くことは禁じられていません。AI が作った中身は、正しさを検証してから投稿することが求められています。

| 項目 | 要点 | 出どころ |
|---|---|---|
| 読み手 | プログラミングの知識と経験を使う人。再利用でき、ほかの人の学びになる情報を求める | 出典 8 |
| 生成 AI | 禁じない。AI が作った中身は、正しさを検証してから投稿する | 出典 8・9 |
| 宣伝 | 宣伝と販売が主な目的の記事は不可 | 出典 10 |
| 題名とタグ | 記事の中身を正確に表す | 出典 10・11 |
| 前提 | ソフトウェアのバージョンと、動かす手順を書く | 出典 11 |
| 引用 | 引いた文とコードは出どころを書く。無断で写さない | 出典 11 |
| 限定共有 | 限定共有を公開に変えると、限定共有へは戻せない | 出典 6 |

## 5. 写し方（依頼者がすること）

依頼者は、次の 4 つの操作で投稿します。AI はこの操作を行わず、返答で順を伝えるだけです。

1. 下書きを、記事のリポジトリの `public/<名前>.md` に写す。
2. 公開するなら `ignorePublish` と `private` を `false` に、限定共有で出すなら `ignorePublish` だけを `false` にする。
3. `npx qiita preview` で見え方を確かめる。
4. `npx qiita publish <名前>` を打つ。

## 6. 出典

参照日は、どれも 2026-12-08 です。

| 番号 | 題名 | 発行元 | URL |
|---|---|---|---|
| 1 | Qiita CLI の README（記事の雛形の欄） | Qiita（GitHub の increments） | https://github.com/increments/qiita-cli/blob/main/README.md |
| 2 | Markdown 記法 チートシート | Qiita | https://qiita.com/Qiita/items/c686397e4a0f4f11683d |
| 3 | Qiita で埋め込み可能なコンテンツ一覧 | Qiita | https://qiita.com/Qiita/items/612e2e149b9f9451c144 |
| 4 | ヘルプ「タグ機能」 | Qiita | https://help.qiita.com/ja/articles/qiita-tag |
| 5 | qiita-markdown の変換の設定（`HARDBREAKS`） | Qiita（GitHub の increments） | https://github.com/increments/qiita-markdown/blob/master/lib/qiita/markdown/filters/qiita_marker.rb |
| 6 | ヘルプ「限定共有投稿について」 | Qiita | https://help.qiita.com/ja/articles/qiita-private-article |
| 7 | ヘルプ「画像のアップロード・削除方法」 | Qiita | https://help.qiita.com/ja/articles/qiita-image-upload |
| 8 | コミュニティガイドライン（2023-11-20 改定） | Qiita | https://help.qiita.com/ja/articles/qiita-community-guideline |
| 9 | コミュニティガイドライン改定のお知らせ（2023-03-20） | Qiita | https://blog.qiita.com/guideline-update-2023-03/ |
| 10 | 利用規約（2024-06-01 改定） | Qiita | https://qiita.com/terms |
| 11 | 良い記事を書くためのガイドライン | Qiita | https://help.qiita.com/ja/articles/qiita-article-guideline |

## 7. 確かめていない物

確かめていない物は 3 つで、どれも検査では FAIL にしません。

| 確かめていない物 | 扱い |
|---|---|
| 題名と本文の字数の上限 | 題名 60 字を目安の WARN にする |
| 通らない HTML のタグの一覧 | 公式の一覧にある形（`<details>`、`<img>`、埋め込み）だけを使う |
| 数式を描く部品の名前 | 公式の書き方（` ```math ` と `` $`x`$ ``）だけを使う |
