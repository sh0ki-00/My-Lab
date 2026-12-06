# 完成例: カートの合計を、あふれと捨てた返り値を止めて C で書く

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた C の完成例です。カートのファイルを読み、品目の数と合計の金額を出します。
> 2. 大きさの掛け算と合計の足し算は、あふれを先に確かめます。確保と読み込みの返り値は、全部受けて確かめます。
> 3. この置き場は `c-check.sh --all` で FAIL 0・WARN 0 です。ただ、clang-tidy と cppcheck と libFuzzer は無いので回していません。

## 1. ファイルと決まりの対応

完成例は、ビルドの設定 2 つと、C のファイル 6 つと、試しのデータと種です。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../references/c-rules.md` の 2 節と同じで、F で始まる番号はファジングの決まりです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `Makefile` | 本番の形と試験の形とファジングのビルド。雛形と同じ | 1、2、3、F2 |
| `compile_flags.txt` | clangd と clang-tidy が読むオプション。雛形と同じ | 1、2 |
| `src/cart.h` | 品目の型。幅の決まった整数（uint32_t）と size_t で書く | 7 |
| `src/cart.c` | 1 行の読み取り、合計、配列の伸ばし方 | 4、5、6、7、8、10 |
| `src/main.c` | 入口。fopen と fclose の結果を確かめる | 5、9 |
| `tests/test_cart.c` | 試験。make test がサニタイザ付きで組み立てて回す | 3 |
| `data/cart.txt` | 3 品の試しのデータ | — |
| `fuzz/fuzz_cart_parse_line.c` | cart_parse_line のファジングの入口 | F1 |
| `fuzz/run_inputs.c` | 種を順に入口へ渡す回し手。雛形と同じ | F3 |
| `fuzz/corpus/cart_parse_line/` | 手で書いた種 4 つ | F3 |

数値（単価、個数、名前の長さの上限 32 バイト）は架空です。決まり 4 と 9 は、破った書き方が完成例に無いことが見本です。破った書き方は `../evals/fixtures/bad/src/bad.c` にあります。

## 2. 直す前と直したあと

直す前のコードには、長さを見ない strcpy と、確かめない malloc がありました。外の値を書式に渡す printf もありました。直したあとは、長さを確かめてから memcpy で写し、確保の結果が NULL でないと確かめます。

```c
/* 直す前: 名前が長いと書きあふれ、確保の失敗を見ず、名前の中の % で書式が壊れる */
char *copy_name(const char *line, size_t count)
{
    char name[32];
    strcpy(name, line);
    char *items = malloc(count * 40);
    printf(name);
    return items;
}
```

直したあとの本体は `src/cart.c` にあります。要は、配列を伸ばす grow の関数です。掛け算の前に `SIZE_MAX / GROWTH / sizeof **items` と比べ、あふれないと分かってから realloc を呼びます。realloc の結果は別の変数で受け、NULL でないときだけ入れ替えます。直す前のコードを c-check に掛けると、コードの行に 3 件が出ます。[禁止の関数] と [書式] の FAIL が 1 件ずつと、[大きさ] の WARN が 1 件です。

## 3. 検査とビルドの結果

完成例の置き場を全体で見た出力は、次のとおりです。2026-12-07 にこの作業ツリーで回した出力で、clang-tidy と cppcheck はどちらも無い環境でした。

```text
$ bash skills/c/scripts/c-check.sh --all skills/c/examples
INFO [道具] clang-tidy・cppcheck が入っていない。回さずに、字句の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS c-check (FAIL 0、WARN 0、見た行 491、ファイル 8、範囲 全体)
```

ビルドは、同じ日に macOS の Apple clang 21 で回しました。本番の形は -Werror 付きで警告 0 件で通り、3 品のデータで `items=3 total_yen=880` を出しました。試験の形は ASan と UBSan 付きで、13 の確かめが全部通りました。

```text
$ make -C skills/c/examples CC=clang BUILD=<一時のディレクトリ> test
PASS test_cart (13 checks, 0 failures)
```

この Mac では、Linux だけで付けるオプション（-Wl,-z,relro など）を通していません。この 2 つのビルドと期待の値は、`../evals/run.sh` が毎回確かめます。

## 4. ファジングの入口

cart_parse_line は、外から来たカートの 1 行を読む関数です。決まり F1 に従い、この関数のために入口を 1 つ置きました。決まりの番号は `../references/fuzzing.md` の 2 節と同じです。

入口は、受け取った入力に NUL を足して cart_parse_line に渡します。関数が CART_OK を返したときは、名前が空でなく枠の中で終わることも確かめます。破れていれば abort で止めるので、落ちた入力として残ります。

2026-12-07 に、同じ Mac の Apple clang 21 で 3 つの形を回しました。結果は次の表のとおりで、ビルドの置き場は一時のディレクトリです。

| 命令 | 結果 |
|---|---|
| `make CC=clang fuzz-check` | 通った。入口と部品が、計装付きで警告 0 件でコンパイルできた |
| `make CC=clang fuzz-regress` | 通った。PASS run_inputs (4 inputs, 0 unreadable) |
| `make CC=clang fuzz` | 回していない。libFuzzer のライブラリが無く、リンクで止まった |

ファジングで見つけた入力と、落ちた入力（crash-<sha1>）は、まだありません。種の 4 つは、試験の `tests/test_cart.c` と同じ形を手で書いた物です。
