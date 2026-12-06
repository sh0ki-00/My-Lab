# 完成例: カートの支払額を、型で漏れを止めて書く

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた Python の完成例です。カートの支払額を、会員かどうかで分けて計算します。
> 2. 外から来た値は object で受けて形を確かめます。客の種類はクラスで分け、match の漏れを assert_never で止めます。
> 3. この置き場は `py-check.sh --all` で FAIL 0・WARN 0 です。ただ、pyright と ruff は入っていないので回していません。

## 1. ファイルと決まりの対応

完成例は、pyproject.toml と 4 つの Python のファイルです。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../references/py-rules.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `pyproject.toml` | 推す設定の全文。雛形と同じ | 4、10 |
| `src/cart.py` | 支払額の計算。客の種類を 2 つのクラスで分ける | 1、9 |
| `src/parse.py` | 外から来た値を object で受けて、Cart に絞る | 1、2、9 |
| `src/config.py` | API ごとの打ち切りの時間を、変えられないクラスで持つ | 9 |
| `src/load.py` | 取得に timeout を付け、例外は from を付けて投げ直す | 6、8 |

数値（打ち切りの 3.0 秒、割引の 10%）は架空です。決まり 3・5・7 は、破った書き方が完成例に無いことが見本です。破った書き方は `../evals/fixtures/bad/src/order.py` にあります。

## 2. 直す前と直したあと

直す前のコードは、型の無い辞書を受けて入れ子が 3 段あり、会員でない客に 0 円を返す不具合がありました。直したあとは、客の種類をクラスで分け、足し忘れを型の検査で止めます。

```python
# 直す前: 型が無く、辞書を持ち回り、会員でない客は 0 円になる
def calc(data, log=[]):
    if data:
        if len(data["items"]) > 0:
            if data["type"] == "member":
                return data["total"] * 0.9
    return 0
```

直したあとの本体は `src/cart.py` にあります。要は、match の最後の `assert_never(cart)` です。Cart に 3 つ目のクラスを足して case を書き忘れると、型の検査の道具がこの行で止めます。直す前のコードを py-check に掛けると、[型ヒント] が 2 件と [既定値] が 1 件で落ちます。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。2026-12-06 にこの作業ツリーで回した出力で、pyright と ruff はどちらも無い環境でした。

```text
$ bash skills/python/scripts/py-check.sh --all skills/python/examples
INFO [道具] pyright・ruff が入っていない。回さずに、構文木の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS py-check (FAIL 0、WARN 0、見た行 126、ファイル 4、範囲 全体)
```

型の誤りが無いことは、pyright を回すまで確かめられていません。確かめたのは 2 つです。Python 3.14 で 4 つのファイルが読み込め、会員の 300 円のカートの支払額は 270 円でした。この 2 つは `../evals/run.sh` が毎回確かめます。
