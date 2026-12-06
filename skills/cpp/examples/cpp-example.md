# 完成例: カートの支払額を、持ち主と型で漏れを止めて書く

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた C++ の完成例です。カートの支払額を、会員かどうかで分けて計算します。
> 2. 値引きの決め方は unique_ptr で持ち、品目は span で渡し、客の種類は enum class で表します。
> 3. この置き場は `cpp-check.sh --all` で FAIL 0・WARN 0 で、守りとサニタイザを付けたビルドで動きます。ただ、clang-tidy は回していません。

## 1. ファイルと決まりの対応

完成例は、ビルドの設定 2 つと、3 つの C++ のファイルです。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../references/cpp-rules.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `Makefile` | 推すビルドの設定。雛形と同じ | 9、10 |
| `compile_flags.txt` | clang-tidy と clangd が読む設定。雛形と同じ | 10 |
| `src/cart.hpp` | 客の種類、品目、値引きの決め方の宣言 | 4、5、7、8 |
| `src/cart.cpp` | 値引きの 2 つの種類と、支払額の計算 | 1、2、6 |
| `src/main.cpp` | 入口。引数で客の種類を受けて、支払額を出す | 3、4 |

数値（ペン 100 円を 3 本、会員の割引 10%）は架空です。決まり 3 は、変換を static_cast だけで書いた所が見本です。決まりを破った書き方は `../evals/fixtures/bad/src/order.cpp` にあります。

## 2. 直す前と直したあと

直す前のコードは、合計を裸の new で確保し、C の形のキャストで割引を計算していました。品目は、ポインタと個数を別々に受けています。

```cpp
// 直す前: 裸の new と delete、C の形のキャスト、ただの enum、ポインタ 1 つで受ける配列
enum Kind { guest, member };

struct Item { long price_yen; long qty; };

long payable(Item* items, int count, Kind kind) {
  long* total = new long(0);
  for (int i = 0; i < count; ++i) *total += items[i].price_yen * items[i].qty;
  long result = kind == member ? (long)(*total * 0.9) : *total;
  delete total;
  return result;
}
```

直す前のコードを cpp-check に掛けると、[new] が 2 件、[キャスト] と [enum] が 1 件ずつ落ちます。途中で例外が出れば、delete まで届かずにメモリが漏れます。小数の 0.9 を掛けるので、円の値が丸めで狂うおそれもあります。

直したあとは、値引きの決め方を `std::make_unique` で作り、持ち主の unique_ptr に解放を任せます。割引は整数の 90 と 100 で計算し、品目は `std::span<const Item>` で受けます。客の種類に 3 つ目を足し、switch の case を書き忘れると、`-Wswitch` が `-Werror` でビルドを止めます。

## 3. 検査とビルドの結果

完成例の置き場を全体で見た出力は、次のとおりです。clang-tidy の無い環境で、2026-12-06 にこの作業ツリーで回した出力です。

```text
$ bash skills/cpp/scripts/cpp-check.sh --all skills/cpp/examples
INFO [道具] clang-tidy が入っていない。回さずに、字句の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS cpp-check (FAIL 0、WARN 0、見た行 122、ファイル 3、範囲 全体)
```

ビルドは、同じ日に Apple clang 21 と libc++ 22.1 で確かめました。試験のビルドはサニタイザと守りの段 DEBUG を付け、出す物のビルドは `_FORTIFY_SOURCE=3` と守りの段 FAST を付けています。どちらも警告 0 件で通り、結果は次の表のとおりです。

| ビルド | 命令 | 客の種類 | 支払額 |
|---|---|---|---|
| 試験 | `make test` | 会員（既定） | 270 |
| 出す物 | `make` のあと、作った app を引数なしで動かす | 会員（既定） | 270 |
| 出す物 | 作った app に guest を渡して動かす | 会員でない客 | 300 |

この 3 つは `../evals/run.sh` が毎回確かめます。作った物は一時の場所に置き、置き場には残しません。決まり 4・6・7 の道具の検査は、clang-tidy を回すまで確かめられていません。
