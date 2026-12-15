---
title: macOS の awk で日本語を == で比べたら、違う語が「等しい」になった
tags:
  - awk
  - macOS
  - ShellScript
  - locale
private: true
updated_at: ''
id: null
organization_url_name: null
slide: false
ignorePublish: true
---

## 起きたこと

Markdown の節ごとに箇条書きの行を数えるスクリプトが、1 と出るはずの所で 3 と出ました。調べると、awk の `==` が「完了条件」と「チェックリスト」を等しいと判定していました。英数字の比較は正しく動くので、日本語を含むファイルを通すまで気づけませんでした。〈書く: 気づいたきっかけ〉

この記事には、同じ症状を手元で再現するコマンドと、直し方 3 つを載せます。macOS の awk で、日本語の見出しや値を条件にしている人に向けて書きました。

## 環境

| 項目 | バージョン |
|---|---|
| macOS | 27.2.1 |
| awk | `/usr/bin/awk`（`awk -version` は `awk version 20200816`） |
| ロケール | `LC_ALL=en_US.UTF-8` で再現 |

## 再現する

次の 1 行で再現します。

```bash
LC_ALL=en_US.UTF-8 /usr/bin/awk 'BEGIN { if ("完了条件" == "チェックリスト") print "等しい"; else print "等しくない" }'
```

```text
等しい
```

字数が違う語どうしでも、等しいと出ます。「東京」と「大阪」でも同じ結果でした。片方が英字の「東京」と「tokyo」は、等しくないと出ます。

実際に困ったのは、次の形のスクリプトです。見出しを変数 `sec` に入れ、「完了条件」の節にある箇条書きだけを数えます。

```bash:count.sh
printf '## 完了条件\n- a\n## チェックリスト\n- b\n- c\n' > sample.md
LC_ALL=en_US.UTF-8 /usr/bin/awk '$1=="##" { sec=$2 } sec=="完了条件" && /^- / { n++ } END { print n+0 }' sample.md
```

```text
3
```

「完了条件」の節の箇条書きは 1 行なので、正しい答えは 1 です。「チェックリスト」の節の 2 行も、同じ節として数えられています。

## 原因

文字列の並び順を決める照合順序（ロケールの `LC_COLLATE`）が、2 つの語を同じ順位にしていました。同じ Mac の Python で `strcoll`（照合順序で 2 つの文字列を比べる関数）を呼ぶと、結果は 0 でした。0 は「順位が同じ」の意味です。

```python:coll.py
import locale

for loc in ["en_US.UTF-8", "ja_JP.UTF-8", "C"]:
    locale.setlocale(locale.LC_ALL, loc)
    print(loc, locale.strcoll("完了条件", "チェックリスト"))
```

```text
en_US.UTF-8 0
ja_JP.UTF-8 423
C 10955
```

`en_US.UTF-8` だけが 0 を返し、awk が等しいと出すロケールと一致します。awk の `==` が照合順序で比べていると考えると、この結果に説明がつきます。

:::note warn
awk のソースコードは読んでいません。「awk が `strcoll` を呼んでいる」は、上の 2 つの結果が一致したことからの推測です。
:::

## 直し方

直し方は 3 つあり、どれも手元で 1 と出ることを確かめました。

| 直し方 | 書き方 | 向いている場面 |
|---|---|---|
| ロケールを C にする | `LC_ALL=C awk '...'` | スクリプト全体で日本語の比較が多い |
| 照合順序だけを C にする | `LC_COLLATE=C awk '...'` | ほかのロケールの設定を変えたくない |
| 正規表現で比べる | `sec ~ /^完了条件$/` | 比べる所が 1〜2 か所だけ |

私は 1 つ目を選び、awk のコマンドの頭に `LC_ALL=C` を付けました。比べる所が後から増えても、同じ誤りを踏まないからです。

```bash
LC_ALL=C /usr/bin/awk '$1=="##" { sec=$2 } sec=="完了条件" && /^- / { n++ } END { print n+0 }' sample.md
```

```text
1
```

`LC_COLLATE=C` は、`LC_ALL` が設定されていると効きません。`LC_ALL` がほかの `LC_` の変数より優先されるためです。`LC_ALL` が空で `LANG=en_US.UTF-8` の環境では、`LC_COLLATE=C` を足すだけで 1 になりました。

## 一緒に見つけたこと

同じロケールでは、`uniq` も 2 つの語を 1 行にまとめました。

```bash
printf '完了条件\nチェックリスト\n' | LC_ALL=en_US.UTF-8 sort | LC_ALL=en_US.UTF-8 uniq | wc -l
```

```text
       1
```

日本語の行を `uniq` で数えているスクリプトも、同じ見直しが要ります。

## 確かめたことと、確かめていないこと

- 確かめた: macOS 27.2.1 の `/usr/bin/awk` で、`en_US.UTF-8` のときだけ再現する。`ja_JP.UTF-8` と `C` では再現しない。
- 確かめた: 配列のキーの `in` と、正規表現の `~` は、`en_US.UTF-8` でも正しく動く。
- 確かめていない: ほかのバージョンの macOS と、gawk（GNU の awk）や Linux の awk での動き。

## まとめ

macOS の awk で日本語の文字列を `==` で比べるなら、`LC_ALL=C` を付けます。`en_US.UTF-8` では違う語が等しいと判定され、エラーメッセージも出ません。英数字だけのテストは通るので、テストデータに日本語の行を 1 つ入れておくと早く気づけます。
