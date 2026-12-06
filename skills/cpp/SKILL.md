---
name: cpp
description: C++ を、持ち主と型で誤りを止める書き方で書く。裸の new と delete を書かずに std::make_unique と std::make_shared で作り、資源はオブジェクトの寿命で持つ（RAII）。C の形のキャストを書かずに名前つきのキャストにし、配列はポインタ 1 つで渡さずに std::span と std::string_view で渡す。列挙は enum class、上書きには override、特別な関数は全部書かないか全部書き、ヘッダに using namespace を書かない。外の入力を読む関数にはファジングの入口を置く。ビルドは -std=c++20 以上にし、警告（-Wall -Wextra -Werror）・守りのコンパイルオプション・標準ライブラリの守りの設定（_GLIBCXX_ASSERTIONS と _LIBCPP_HARDENING_MODE）を付け、試験は -fsanitize=address,undefined で回す。cpp-check が git diff の足した行を C++ の字句で読み、ビルドの設定の中身を読み、clang-tidy は入っていれば回す。.h は c のスキルが受け持つ。Use when writing or reviewing C++ code (.cpp, .cc, .cxx, .hpp, .hh, .hxx), setting up a Makefile, CMakeLists.txt or compile_flags.txt for C++, choosing warning, hardening, sanitizer or standard library hardening flags, checking a diff against the C++ Core Guidelines, or adding fuzz targets. Triggers: C++, c++, cpp, .cpp, .hpp, Core Guidelines, C++ Core Guidelines, cpp-check, make_unique, RAII, enum class, _GLIBCXX_ASSERTIONS, _LIBCPP_HARDENING_MODE, 標準ライブラリの守り, ファジング, libFuzzer.
---

# cpp — 持ち主と型で誤りを止め、差分の行を cpp-check で確かめる

## いつ使うか

C++ のコードを書くとき、直すとき、レビューするときに使う。C++ のビルドの設定（Makefile、CMakeLists.txt、compile_flags.txt）を新しく置くときや、警告と守りのオプションを選ぶ依頼も同じである。C のコードと .h は `c` のスキルが受け持つ。どちらの言語でも読まれるヘッダは、両方の検査を回す。

## 先に読むもの

- `references/cpp-rules.md`（10 の決まりと規則の番号、推すビルドの設定と理由、標準ライブラリの守りの段、字句の照合の決まり、許す注釈の形、範囲と道具、確かめていない物）。
- `templates/Makefile` と `templates/compile_flags.txt`（写す設定）と、`examples/cpp-example.md`（完成例の説明。本体は `examples/src/` の 3 つの C++ のファイル）。
- `skills/c/references/fuzzing.md`（ファジングの 5 つの決まり F1〜F5。C と C++ で同じなので、c のスキルの 1 本を読む）。雛形は `templates/fuzz/fuzz_target.cpp` と `templates/fuzz/run_inputs.cpp`、完成例は `examples/fuzz/`。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 確保した資源に、持ち主がいるか。new と delete を自分で書かず、unique_ptr などに解放を任せる。
2. 型の取り違えを、コンパイラが止めるか。列挙は enum class にし、変換は名前つきのキャストで種類を書く。
3. 試験のビルドが、範囲の外の読み書きを止めるか。サニタイザと、標準ライブラリの守りの DEBUG の段を付ける。
4. 黙らせている所（cpp-check-ok、警告を消すオプション）に、なぜ正しいかの理由が書いてあるか。
5. 古いコードを直していないか。回していない道具の結果を書いていないか。clang-tidy が無いなら、そう書く。
6. 外の入力を読む関数に、ファジングの入口と種があるか。libFuzzer で回せないなら「ファジングは回していない」と書く。

## 手順

1. 対象のディレクトリから上に、ビルドの設定があるかを見る。プロジェクトに無ければ `templates/Makefile` と `templates/compile_flags.txt` を写す。CMake のプロジェクトでは、`references/cpp-rules.md` の 3 節の見本の値を足す。足す前に、依頼の範囲に設定の変更が入るかを確かめる。終わりの印: 版・警告・守り・標準ライブラリの守り・サニタイザの値が揃っている。
2. 型から書く。種類は enum class、まとまったデータは特別な関数を書かない構造体にする。並びは std::span、文字列の参照は std::string_view で受ける。
3. 実装する。資源は std::make_unique で作り、変換は static_cast で書く。上書きする関数には override を付け、ヘッダでは名前を std:: のように修飾する。
4. 検査を通す。`bash skills/cpp/scripts/cpp-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。終わりの印: `RESULT: PASS cpp-check`。WARN は、直すか、直さない理由を報告に書く。
5. 試験のビルドで動かす。`make test`（サニタイザ付き）を回し、止まらずに期待の値が出ることを確かめる。コンパイラが無ければ、回していないと書く。
6. 道具の結果を写す。INFO の行で clang-tidy が無いと出たら、そのまま報告に写す。道具は入れず、入れる提案は承認の判断として返す。
7. 外の入力を読む関数（parse・decode などの名前）が増えたら、入口を書く。`templates/fuzz/` の 2 つを写し、入口には extern "C" を付け、種を fuzz/corpus/<関数名>/ に置く。`make fuzz-check` と `make fuzz-regress` を回し、libFuzzer のある環境なら `make fuzz` も回す。終わりの印: [入口] と [置き場] の WARN が 0。
8. ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コードとビルドの設定 | リポジトリ（依頼で決まった置き場） | 呼んだ役割（`backend` など）、レビューの人 |
| cpp-check の RESULT と INFO の行、`make test` の結果 | 完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| 道具の導入の提案（clang-tidy が無いとき） | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に C++ のファイルがあれば同じ cpp-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- 裸の new と delete を書くこと。要るときは `cpp-check-ok: <理由>` の注釈を付け、理由の無いまま通さない。
- ヘッダの名前空間の範囲に using namespace を書くこと。守りを外すオプション（`-fno-stack-protector`、`-w`、`_LIBCPP_HARDENING_MODE_NONE`）を書くこと。この 2 つに、許す注釈は無い。
- 検査を通すために、依頼の外の古いコードを直すこと。`--all` の結果を、差分の結果として報告すること。
- サニタイザ付きのビルドを回していないのに「メモリの誤りは無い」と書くこと。承認なしに clang-tidy を入れること。
- `make fuzz` を回していないのに「ファジングで落ちなかった」と書くこと。ファジングのビルドからサニタイザを外すこと。

## 提出前の確認

1. `bash skills/cpp/scripts/cpp-check.sh --base <ブランチ> <ディレクトリ>` が PASS（new、キャスト、enum、using、オプション、設定）。
2. WARN（ビルドの設定の欠け、入口、置き場）を直したか、直さない理由を書いた。
3. `make test`（または同じオプションの試験のビルド）の結果を書いた。入口があれば `make fuzz-check` と `make fuzz-regress` の結果も書いた。回せなければ、回していないと書いた。
4. INFO の行（道具が無い、差分の外にある指摘の件数）を、報告にそのまま写した。
5. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
