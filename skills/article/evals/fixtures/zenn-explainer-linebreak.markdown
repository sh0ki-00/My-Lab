---
title: "長すぎる一文を、37 行の Python で下書きから見つける"
emoji: "📏"
type: "tech"
topics: ["python", "markdown", "lint"]
published: false
---

## この記事で作る物

Markdown の下書きから、60 字を超えた文を行番号つきで出すスクリプトを作ります。
コードブロックと表は数えず、本文の文だけを見ます。
Python の標準ライブラリだけで動きます。
行数は 37 行です。

下書きの長い文を、手元の小さなスクリプトで見つけたい人に向けて書きました。文章の検査には textlint のようなツールがあります。ここでは「長い文を見つける」の 1 つに絞り、仕組みが全部読める大きさにしました。自分のルールを足したい人は、ここから書き足せます。

## 動かした環境

| 項目 | バージョン |
|---|---|
| Python | 3.12.7 |
| OS | macOS 27.2.1 |

## 先に結果を見る

次の下書きを `draft.md` として保存します。2 つ目の段落が、わざと長くしてある文です。

````markdown:draft.md
# 下書き

キャッシュを入れた理由は、一覧の表示が遅かったからです。

調べてみると、一覧を開くたびに同じ集計の問い合わせが 3 回走っていて、しかも結果は 1 時間に 1 回しか変わらないことが分かったので、集計の結果を 10 分だけ覚えておくことにしました。

```python
cache.set("summary", value, timeout=600)  # このコメントはどれだけ長くても数えません。コードの中の文は対象の外だからです。数えると誤って落ちます。
```

| 項目 | 値 |
|---|---|
| 表の中の長い文は数えません。表は文ではなく、欄ごとに読む物だからです。ここも対象の外に置いています。 | 1 |

`timeout` は秒で渡します。
````

スクリプトに渡すと、長い文が 1 件だけ出ます。

```bash
python3 long_sentences.py draft.md
```

```text
draft.md:5: 95 字: 調べてみると、一覧を開くたびに同じ集計の…
60 字を超えた文: 1 件
```

コードのコメントと表の中の文は、60 字を超えていても出ません。

## スクリプトの全体

```python:long_sentences.py
"""Markdown の本文から、長い文を見つける。使い方: python3 long_sentences.py <ファイル> [上限の字数]"""
import re
import sys

FENCE = re.compile(r"^(```|~~~)")
SKIP = re.compile(r"^(#|\||>|!\[|:::)")  # 見出し、表、引用、画像、囲みの記法
END = re.compile(r"(?<=[。！？])")


def prose_lines(path):
    in_code = False
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            text = line.strip()
            if FENCE.match(text):
                in_code = not in_code
                continue
            if in_code or not text or SKIP.match(text):
                continue
            yield no, re.sub(r"`[^`]*`", "X", text)  # 行内のコードは 1 字と数える


def main():
    path = sys.argv[1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    found = 0
    for no, text in prose_lines(path):
        for sentence in END.split(text):
            if len(sentence) > limit:
                found += 1
                print(f"{path}:{no}: {len(sentence)} 字: {sentence[:20]}…")
    print(f"{limit} 字を超えた文: {found} 件")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
```

## 仕組みは 3 段

やっていることは、本文の行を選ぶ、文に切る、字数を比べるの 3 段です。

### 1. 本文の行だけを選ぶ

`prose_lines` が、数えない行を先に捨てます。コードブロックは、囲みの行（バッククォート 3 つかチルダ 3 つ）で出入りを切り替えます。見出し・表・引用・画像は、行の頭の記号で見分けます。

行内のコードは、`re.sub` で 1 字の `X` に置き換えました。長い関数名を 1 つ書いただけで、文が長いと判定されるのを避けるためです。

### 2. 文に切る

`END` は、句点と感嘆符と疑問符の直後で切る正規表現です。`(?<=...)` は後読みと呼ばれ、「直前がこの字である位置」に当たります。字そのものは消さないので、切った文の末尾に句点が残ります。

### 3. 字数を比べる

Python の `len` は、文字列を文字の数で数えます。日本語の 1 字も 1 と数えるので、バイト数から字数を出す手間がありません。上限は 2 つ目の引数で変えられます。

```bash
python3 long_sentences.py draft.md 100
```

```text
100 字を超えた文: 0 件
```

:::message
終了コードは、長い文があれば 1、無ければ 0 です。commit の前の検査や CI に、そのまま組み込めます。
:::

## 割り切った所

小さく保つために、次の 3 つは扱っていません。

- 1 つの文が 2 行に分かれている下書き。行ごとに切るので、別の文として数えます。
- 箇条書きの中の文。行の頭の記号を付けたまま数えるので、2 字ほど長く出ます。
- 4 つ以上のバッククォートで囲んだコードブロックの入れ子。

:::details 入れ子のコードブロックを扱うなら
囲みを開いた行のバッククォートの数を覚え、同じ数以上の行だけを閉じる行と見ます。`in_code` を真偽ではなく、開いた囲みの文字列で持つ形に変えます。
:::

## まとめ

長い文を見つけるだけなら、標準ライブラリの正規表現で足ります。捨てる行を先に決めると、文に切る所と数える所は 1 行ずつで書けました。割り切った 3 つは、必要になった物から足せば十分です。
