# 完成例: 支払い額の関数を、code-check の指摘で直す

> **3 行でわかる要約**
> 1. 会員の割引の計算を、code-check の指摘に沿って直した例です。ファイル名と行番号は架空です。
> 2. 直す前は FAIL 8 件と WARN 1 件で、名前・入れ子・握りつぶしなどが落ちました。
> 3. 直したあとのコードは同じディレクトリの 3 つのファイルで、FAIL 0 件・WARN 0 件です。

## 用語

この例に出る言葉を、先にまとめます。

| 用語 | 意味 |
|---|---|
| code-check | 差分の足した行に、コードの書き方の決まりを掛ける検査 |
| ガード節 | 関数の頭で、条件に合わないときにすぐ return する書き方 |
| 判別できるユニオン | kind のような共通の印の欄で、どの形かを型の上で見分けられる型の組 |
| 表明 | 起こりえない前提を、コードに書いて確かめること。ここでは never の型で書く |

## 1. 直す前の検査の出力

直す前のコードは、試験の負例 `../evals/fixtures/bad_price.ts` と `../evals/fixtures/bad_sync.py` と同じ中身です。架空の置き場 src/order に置き、`--all` で全体を見ました。

```text
$ bash skills/coding/scripts/code-check.sh --all src/order/price.ts src/order/sync.py
FAIL src/order/price.ts:2 [TODO] 持ち主の無い TODO。「TODO(担当名):」にする
FAIL src/order/price.ts:3 [名前] 「data」は中身を表さない。何の値かを名前にする（例: cartItems）
FAIL src/order/price.ts:6 [入れ子] 入れ子が 4 段。ガード節で早めに return する
WARN src/order/price.ts:7 [数値の直書き] 0.9 に名前が無い。定数にする（例: TAX_RATE）
FAIL src/order/price.ts:17 [握りつぶし] 空の catch。扱うか、理由を書いて投げ直す
FAIL src/order/sync.py:2 [否定の名前] 「disable_retry」は否定の名前。肯定の is・has・can・should で始める（例: disable_ssl → use_ssl）
FAIL src/order/sync.py:9 [握りつぶし] except: pass。扱うか、理由を書いて投げ直す
FAIL src/order/sync.py:11 [コメントアウト] コメントアウトしたコードが残っている。消す（履歴は git に残る）
FAIL src/order/sync.py:12 [TODO] 持ち主の無い FIXME。「FIXME(担当名):」にする
RESULT: FAIL code-check (FAIL 8、WARN 1、見た行 33)
```

ふだんは `--all` を付けず、`--base main` の差分の足した行だけを見ます。古いコードを直す依頼でないときに、触っていない行で鳴らないようにするためです。

## 2. 直し方

指摘ごとに、決まりの表（`../references/coding-rules.md` の 1 節）の番号で直しました。直す前は会員でない客に 0 を返す不具合があったので、tdd の手順で再現の試験を先に書いてから直しています。

| 指摘 | 直し方 | 決まり |
|---|---|---|
| 名前の data | 型を Cart にし、引数の名前を cart にした | 1 |
| 入れ子 4 段 | 空のカートをガード節で先に返し、客の種類は switch で分けた | 7 |
| 数値の 0.9 | 割引の率を MEMBER_DISCOUNT_RATE にし、1 か所に置いた | 4、10 |
| 空の catch | fetch の失敗を握りつぶさず、呼び出し側へそのまま投げた | 9 |
| 否定の名前 | disable_retry をやめ、送り直しの回数 MAX_ATTEMPTS にした | 3 |
| except: pass | 回線の切れだけを捕まえて送り直し、回数を超えたら SyncError を投げた | 9 |
| コメントアウト | 消した。前の書き方は git の履歴に残る | 5 |
| 持ち主の無い TODO と FIXME | その場で直し、印を消した。残すなら TODO(担当名): の形にし、Issue の番号は commit 文か PR 本文に書く | 6 |

客の種類の switch には、never の型で表明を置きました。新しい種類を足したとき、case の書き忘れを型の検査が止めます。

## 3. 直したあとの検査の出力

直したあとのコードは、`payable.ts` と `sync_orders.py` と `rotate_logs.sh` です。3 つとも、全体を見ても指摘が 0 件でした。

```text
$ bash skills/coding/scripts/code-check.sh --all payable.ts sync_orders.py rotate_logs.sh
RESULT: PASS code-check (FAIL 0、WARN 0、見た行 77)
```

機械で見ない決まり（単位の名前、DRY、割れ窓、曳光弾）は、`../templates/code-self-check.md` の点検の一覧で確かめます。
