---
name: c
description: C を、書きあふれと未定義の動作を止める書き方で書く。警告を -Wall -Wextra -Werror で最も高い段にし、守りのコンパイルオプション（_FORTIFY_SOURCE=3 と -O2、-fstack-protector-strong ほか OpenSSF の手引きの推す物）を付けてビルドし、試験は -fsanitize=address,undefined で回す。gets・strcpy・strcat・sprintf・vsprintf を使わず、malloc・calloc・realloc・fopen・read・write の返り値を捨てず、確保の大きさの掛け算はあふれを確かめて calloc にし、書式の文字列に外の値を渡さない。整数は stdint.h の幅の決まった型と size_t で書き、変数は宣言の行で初期化し、ファイルの中だけの関数は static にする。外の入力を読む関数にはファジングの入口を置き、そのビルドにサニタイザを付ける。番号は CERT C の規則を指す。c-check が git diff の足した行を C の字句で読み、Makefile・CMakeLists.txt・compile_flags.txt の中身を読み、clang-tidy と cppcheck は入っていれば回す。C++ は cpp のスキルが受け持つ。Use when writing or reviewing C code (.c and .h files), setting up a Makefile, CMakeLists.txt or compile_flags.txt for C, choosing warning, hardening or sanitizer flags, checking a diff against CERT C, or adding fuzz targets. Triggers: C 言語, C のコード, .c, .h, CERT C, c-check, Makefile の警告, 守りのコンパイルオプション, _FORTIFY_SOURCE, サニタイザ, AddressSanitizer, strcpy, sprintf, gets, malloc の返り値, ファジング, libFuzzer.
---

# c — C の書きあふれと未定義の動作を止め、差分の行を c-check で確かめる

## いつ使うか

C のコード（.c と .h）を書くとき、直すとき、レビューするときに使う。C のビルドの設定を新しく置くときも使う。Makefile、CMakeLists.txt、compile_flags.txt が当たり、警告と守りのオプションを決める依頼も同じである。C++ のコードは `cpp` のスキルを開く。

## 先に読むもの

- `references/c-rules.md`（10 の決まりと CERT C の番号、推すオプションの全文と理由、ビルドの設定の読み方）。
  後ろの節には、字句の照合と許す注釈の形がある。範囲と道具、確かめていない物も、同じ文書の終わりにある。
- `references/fuzzing.md`（ファジングの 5 つの決まり F1〜F5、入口の書き方、ビルドの 3 つの形、手元で回せない物）。cpp のスキルもこの 1 本を読む。
- `templates/Makefile` と `templates/compile_flags.txt`（写す設定）と `examples/c-example.md`（完成例の説明。本体は `examples/src/` と `examples/tests/`）。
- `templates/fuzz/fuzz_target.c`（入口の雛形）と `templates/fuzz/run_inputs.c`（種を順に流す回し手）。完成例は `examples/fuzz/`。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 長さを受け取らない関数で、書き込む先をあふれさせていないか。文字列は長さを渡す関数で写す。
2. 失敗を返す呼び出しは、結果を全部受けて確かめたか。確保・開く・読む・書くの 4 つは特に落とさない。
3. 大きさと金額の計算が、型の幅の中に収まると先に確かめたか。符号の違う型を混ぜて変換していないか。
4. 守りのオプションとサニタイザを、ビルドの設定に書いたか。手元で付けただけで済ませていないか。
5. 古いコードを直していないか。検査の既定は差分の行だけで、依頼の外のファイルは変えない。
6. 回していない道具の結果を書いていないか。clang-tidy が無いなら「clang-tidy は回していない」と書く。
7. 外の入力を読む関数に、ファジングの入口と種があるか。libFuzzer で回せないなら「ファジングは回していない」と書く。

## 手順

1. 対象のディレクトリに、ビルドの設定と compile_flags.txt があるかを見る。無ければ `templates/` の 2 つを写す。CMake のプロジェクトなら、`references/c-rules.md` の 3 節の表のオプションを add_compile_options に足す。足す前に、依頼の範囲に設定の変更が入るかを確かめる。終わりの印: 警告の 3 つ、_FORTIFY_SOURCE と最適化、スタックの守り、試験のサニタイザが書いてある。
2. 型から書く。整数は uint32_t や size_t のように幅の決まった型にし、外から来る数は strtoul で読んで範囲を確かめる。ファイルの中だけで使う関数は static にする。
3. 実装する。文字列は長さを確かめてから memcpy か snprintf で写す。確保は calloc にする。伸ばすときは、積が SIZE_MAX 以下だと確かめてから realloc を呼ぶ。結果は別の変数で受ける。返り値は全部受け、失敗の道で確保した物を放す。
4. 検査を通す。`bash skills/c/scripts/c-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。終わりの印: `RESULT: PASS c-check`。WARN は、直すか、直さない理由を報告に書く。
5. ビルドと試験を回す。`make` と `make test` で、-Werror の本番の形とサニタイザの試験の形を両方通す。clang か make が無ければ、回していないと報告に書く。
6. 道具の結果を写す。INFO の行で clang-tidy・cppcheck が無いと出たら、そのまま報告に写す。道具は入れず、入れる提案は承認の判断として返す。
7. 外の入力を読む関数（parse・decode などの名前）が増えたら、入口を書く。`templates/fuzz/` の 2 つを写し、種を fuzz/corpus/<関数名>/ に置く。`make fuzz-check` と `make fuzz-regress` を回し、libFuzzer のある環境なら `make fuzz` も回す。終わりの印: [入口] と [置き場] の WARN が 0。
8. ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コードとビルドの設定 | リポジトリ（依頼で決まった置き場） | 呼んだ役割（`backend` など）、レビューの人 |
| c-check の RESULT と INFO の行、make test の結果 | 完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| 道具の導入の提案（clang-tidy、cppcheck が無いとき） | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に .c か .h があれば同じ c-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- gets・strcpy・strcat・sprintf・vsprintf を書くこと。この 5 つに、許す注釈は無い。
- 確保・開く・読む・書くの返り値を、理由の注釈なしに捨てること。
- -Werror・_FORTIFY_SOURCE・スタックの守りを外して、検査やビルドを通すこと。-fno-stack-protector と -Wno-error を足すことも同じである。
- 検査を通すために、依頼の外の古いコードを直すこと。`--all` の結果を、差分の結果として報告すること。
- サニタイザ付きの試験を回していないのに「記憶の誤りは無い」と書くこと。承認なしに clang-tidy・cppcheck を入れること。
- `make fuzz` を回していないのに「ファジングで落ちなかった」と書くこと。ファジングのビルドからサニタイザを外すこと。

## 提出前の確認

1. `bash skills/c/scripts/c-check.sh --base <ブランチ> <ディレクトリ>` が PASS（オプション、禁止の関数、返り値、書式、設定）。
2. WARN（大きさの掛け算、realloc を元の変数に入れる文、推す警告と守りの欠け、入口、置き場）を直したか、直さない理由を書いた。
3. `make` と `make test` が通った。入口があれば `make fuzz-check` と `make fuzz-regress` も通った。通していないなら、その理由を書いた。
4. INFO の行（道具が無い、差分の外にある指摘の件数）を、報告にそのまま写した。
5. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
