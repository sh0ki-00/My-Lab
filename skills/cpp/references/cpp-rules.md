# C++ の決まり

> **3 行でわかる要約**
> 1. C++ の 10 の決まりと、推すビルドの設定です。規則の番号は C++ Core Guidelines（C++ の書き方の指針）を指します。
> 2. 検査の cpp-check は、既定で git diff の足した行だけを見ます。ビルドの設定だけは、差分ではなく中身を読みます。
> 3. 道具の clang-tidy（C++ の静的検査の道具）は、入っていれば回します。無ければ、字句の照合だけで判定します。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| RAII | 資源（メモリ、ファイル、ロック）を、オブジェクトの寿命に結び付けて持つ書き方。寿命が尽きると自動で手放す |
| 裸の new と delete | unique_ptr などの持ち主を通さずに、自分で確保と解放を書くこと |
| placement new | 確保済みの場所に、オブジェクトを作るだけの new。確保はしない |
| C の形のキャスト | `(int)x` の形の型の変換。何の変換かが字面から分からない |
| 名前つきのキャスト | static_cast・const_cast・reinterpret_cast など、変換の種類を名前で書く形 |
| 特別な関数 | デストラクタ、コピーとムーブのコンストラクタ、コピーとムーブの代入の 5 つ |
| サニタイザ | 試験のビルドに仕掛けを入れ、範囲の外の読み書きや未定義の動作を、動かした時に止める仕組み |
| 標準ライブラリの守り | 標準ライブラリの中に、範囲の確かめなどの前提の確かめを入れる設定 |
| ヘッダ | 宣言を書き、ほかのファイルが `#include` で取り込むファイル。ここでは .hpp・.hh・.hxx |

## 2. 10 の決まり

決まりは 10 個で、調査報告書の 11-5 節の表が元です。「出どころ」の列の規則の番号と題は、2026-12-06 に指針の本文で確かめました。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | 裸の new と delete を書かない。std::make_unique と std::make_shared で作る | R.11「Avoid calling new and delete explicitly」、R.22「Use make_shared() to make shared_ptrs」、R.23「Use make_unique() to make unique_ptrs」 | cpp-check の [new] |
| 2 | 資源は、オブジェクトの寿命で持つ（RAII） | R.1「Manage resources automatically using resource handles and RAII」 | 人の確認 |
| 3 | C の形のキャストを書かない。名前つきのキャストにする | ES.49「If you must use a cast, use a named cast」 | cpp-check の [キャスト] |
| 4 | 配列をポインタ 1 つで渡さない。std::span と std::string_view で渡す | I.13「Do not pass an array as a single pointer」 | clang-tidy（入っていれば） |
| 5 | 列挙は `enum class` で書く | Enum.3「Prefer class enums over "plain" enums」 | cpp-check の [enum] |
| 6 | 上書きする関数には override を付ける | C.128「Virtual functions should specify exactly one of virtual, override, or final」 | clang-tidy（入っていれば） |
| 7 | 特別な関数は、全部書かないか、全部書く | C.20「If you can avoid defining default operations, do」、C.21「If you define or =delete any copy, move, or destructor function, define or =delete them all」 | clang-tidy（入っていれば） |
| 8 | ヘッダの名前空間の範囲に `using namespace` を書かない | SF.7「Don't write using namespace at global scope in a header file」 | cpp-check の [using] |
| 9 | 標準ライブラリの守りの設定を有効にする | libstdc++ と libc++ の文書、OpenSSF の手引き | cpp-check の [オプション] |
| 10 | 警告・守りのコンパイルオプション・サニタイザを付け、版は C++20 以上にする | OpenSSF の手引き、c の決まり 1〜3 | cpp-check の [オプション] |

決まり 9 の出どころは、調査報告書の案から替えました。C++26 の話ではなく、今使える 2 つの標準ライブラリの設定を元にします。C++26 の話は本文で確かめておらず、8 章に残します。決まり 10 には、調査報告書に無かった「C++20 以上」を足しました。std::span（配列を長さつきで渡す型）が C++20 から入るので、決まり 4 を守るのに要るからです。

ファジングの 5 つの決まり（F1〜F5）は、c のスキルの `../../c/references/fuzzing.md` にあります。C と C++ で同じ決まりなので、1 本にまとめました。C++ の入口だけの書き方（extern "C" と std::span）も、その文書の 3 節にあります。

## 3. 推すビルドの設定

推す設定は、雛形の `../templates/Makefile` と `../templates/compile_flags.txt` の 2 つです。完成例の `../examples/` にも同じ中身を置き、一致は cpp-check の自己試験が確かめます。Makefile は 2 つのビルドを持ち、出す物のビルドと試験のビルドで、付けるオプションを分けています。

| ビルド | 付けるオプション | 目的 |
|---|---|---|
| 出す物（`make`） | 警告、守りのコンパイルオプション、`_FORTIFY_SOURCE=3`、標準ライブラリの守り FAST、`-O2` | 出す物に、軽い守りを常に入れる |
| 試験（`make test`） | 警告、守りのコンパイルオプション、サニタイザ、標準ライブラリの守り DEBUG、`-O1 -g` | 試験で、範囲の外の読み書きと未定義の動作を止める |

試験のビルドには `_FORTIFY_SOURCE` を付けません。OpenSSF の手引きが、サニタイザと組めないと書いているからです。

compile_flags.txt は、clang-tidy と clangd が読む設定です。clangd はエディタの補完の道具で、設定には 1 行に 1 つのオプションを書きます。全文は次のとおりです。

```text
-std=c++20
-Wall
-Wextra
-Wpedantic
-Werror
-Wconversion
-Wsign-conversion
-Wformat=2
-Wimplicit-fallthrough
-D_GLIBCXX_ASSERTIONS
-D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST
```

オプションごとの理由と出どころは、次の表のとおりです。OpenSSF の手引きは、2026-08-20 の版を 2026-12-06 に読みました。

| オプション | 理由 | 出どころ |
|---|---|---|
| `-std=c++20` | std::span を使うため。決まり 4 | 社内の決め |
| `-Wall -Wextra -Wpedantic` | 見落としやすい書き方を警告にする | OpenSSF の手引き、c の決まり 1 |
| `-Werror` | 警告をエラーにする。手引きは、開発のビルドにだけ付けるとする | OpenSSF の手引き、c の決まり 1 |
| `-Wconversion -Wsign-conversion` | 値が欠ける変換と、符号の違う型の混ぜ方を警告にする | OpenSSF の手引き |
| `-Wformat=2 -Werror=format-security` | 書式の文字列の誤りを警告とエラーにする | OpenSSF の手引き |
| `-Wimplicit-fallthrough` | switch の break の書き忘れを警告にする | OpenSSF の手引き |
| `-U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3` | 長さの分かる書き込みを、動かす時に確かめる。前の `-U` は、配布元の既定の値と重ねないため | OpenSSF の手引き、c の決まり 2 |
| `-fstack-protector-strong` | スタックの書き換えを、関数の出口で見つける | OpenSSF の手引き、c の決まり 2 |
| `-fstrict-flex-arrays=3` | 構造体の末尾の配列の大きさを、厳しく扱う。GCC 13、Clang 16 から | OpenSSF の手引き |
| `-D_GLIBCXX_ASSERTIONS` | libstdc++（GCC の標準ライブラリ）の前提の確かめを入れる | OpenSSF の手引き、libstdc++ の文書 |
| `-D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST` | libc++（Clang の標準ライブラリ）の、軽い守りを入れる | OpenSSF の手引き、libc++ の文書 |
| `-fsanitize=address,undefined` | 試験のビルドで、範囲の外の読み書きと未定義の動作を止める | OpenSSF の手引き、c の決まり 3 |
| `-fno-sanitize-recover=all -fno-omit-frame-pointer` | 見つけたら止め、止まった場所を追えるようにする | 社内の決め、OpenSSF の手引き |
| `-fstack-clash-protection -fPIE -pie`、`-Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack` | Linux でだけ付ける。macOS の clang と ld は受け付けないか、既定で入っている | OpenSSF の手引き |
| `-fcf-protection=full`、`-mbranch-protection=standard` | Linux の x86_64 と AArch64 で、飛び先の書き換えを止める | OpenSSF の手引き |

`-fstack-clash-protection` と `-pie` は、2026-12-06 にこの Mac の Apple clang 21 で試し、使われないオプションとして `-Werror` で止まりました。そこで、Makefile は Linux のときだけ足します。

CMake（ビルドの設定を作る道具）で書くときの見本は、次のとおりです。cpp-check は、この見本が [オプション] で落ちないことを自己試験で確かめます。

```cmake
cmake_minimum_required(VERSION 3.24)
project(sample_app LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(app src/main.cpp src/cart.cpp)
set_target_properties(app PROPERTIES COMPILE_WARNING_AS_ERROR ON)
target_compile_options(app PRIVATE
  -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion
  -Wformat=2 -Wimplicit-fallthrough -Werror=format-security
  -fstack-protector-strong)
target_compile_definitions(app PRIVATE
  _GLIBCXX_ASSERTIONS
  _LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST
  $<$<CONFIG:Release>:_FORTIFY_SOURCE=3>)
target_compile_options(app PRIVATE
  $<$<CONFIG:Debug>:-fsanitize=address,undefined>
  $<$<CONFIG:Debug>:-fno-omit-frame-pointer>)
target_link_options(app PRIVATE $<$<CONFIG:Debug>:-fsanitize=address,undefined>)
```

## 4. 標準ライブラリの守り

標準ライブラリの守りは、使う標準ライブラリで設定の名前が違います。雛形は 2 つを両方書き、使わない側の設定は効かないだけです。

| 標準ライブラリ | 設定 | 段 | 中身 |
|---|---|---|---|
| libstdc++ | `_GLIBCXX_ASSERTIONS` | 1 つ | 文字列の範囲の確かめや、スマートポインタの空の確かめなど、前提の確かめを入れる。最適化なしでは既定で入り、最適化ありでは入らない |
| libc++ | `_LIBCPP_HARDENING_MODE_NONE` | 守りなし | 確かめを全部外す。雛形では使わず、cpp-check は FAIL にする |
| libc++ | `_LIBCPP_HARDENING_MODE_FAST` | 速い | 守りに効く軽い確かめだけを入れる。出す物に使う |
| libc++ | `_LIBCPP_HARDENING_MODE_EXTENSIVE` | 広い | FAST に、守りに関わらない確かめを足す。少し遅くなる |
| libc++ | `_LIBCPP_HARDENING_MODE_DEBUG` | 全部 | 重い確かめまで全部入れる。出す物には使わず、試験のビルドに使う |

OpenSSF の手引きは、多くの C++ のプログラムの出す物に、`_GLIBCXX_ASSERTIONS` か FAST を推しています。手引きは、libstdc++ の版によっては 6% までの遅れの報告があるとも書いています。libc++ の文書は、どの段を既定にするかは配布元が決めるとし、設定はヘッダを読み込む前に定めるよう求めています。

この Mac の libc++ は 22.1 です。2026-12-06 に FAST の段で範囲の外の添字を読ませると、プログラムはその場で止まりました。

## 5. 字句の照合の決まり

cpp-check は、C++ を読む簡単な字句の読み取りで、コメントと文字列の中身を空白にしてから照合します。生の文字列リテラル（`R"区切り(…)区切り"` の形）と、数の区切りの `'`（`1'000'000`）も読み分けます。`#` で始まる前処理の行は見ません。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [new] | `new T(…)`、`new (std::nothrow) T`、`delete p`、`delete[] p` | placement new（`new (buf) T`）、`operator new` の宣言と呼び出し、`= delete`、`#include <new>` |
| [キャスト] | `(int)x`、`(char*)p`、`(unsigned char)c`、`(std::uint8_t)c`、`(void)f()`、`return (Meter)f;` | 関数の宣言と呼び出し（`f(int)`、`sizeof(int)`）、`(std::max)(a, b)`、`(a) * b`、`if (x) y = 1;` |
| [enum] | `enum Color {…}`、`enum Level : int {…}` | `enum class`、`enum struct`、`using enum Color;` |
| [using] | ヘッダの、全体の範囲と名前空間の中の `using namespace std;` | 関数の中の `using namespace`、`using namespace std::literals;`、.cpp の中の物 |
| [オプション] | 下の表の欠けと、守りを外すオプション | 決まりの値が揃ったビルドの設定 |

[キャスト] は、括弧の中身が型に見え、前が式の始まり（`=`、`(`、`return` など）で、後ろが値の始まりのときに落とします。中身が名前だけの型（`(Meter)`）は、後ろに名前・数・文字列が続くときだけ落とします。`(a) * b` のような掛け算と取り違えないためです。ES.49 は `(void)` への変換も落とすので、cpp-check も落とします。値を捨てるときは `[[maybe_unused]]` か `std::ignore = f();` にします。

ES.49 は `int(x)` の形の変換も落とすとしています。cpp-check は、コンストラクタの呼び出しと見分けられないので、この形を見ません。

[using] の範囲は、SF.7 の「全体の範囲」より少し広くしています。名前空間の中の `using namespace` も、その名前空間を開く全部のファイルに漏れるからです。SF.7 の例外の `using namespace std::literals;` は通します。

[オプション] は、ビルドの設定の中身を読んで、次の値を求めます。Makefile と CMake の設定では、`#` から後ろはコメントとして読みません。

| 求める値 | ビルドの設定（Makefile、CMakeLists.txt） | compile_flags.txt |
|---|---|---|
| C++ の版 | `-std=c++20` 以上、`CMAKE_CXX_STANDARD 20` 以上、`cxx_std_20` 以上 | `-std=c++20` 以上 |
| 警告 | `-Wall`、`-Wextra` | `-Wall`、`-Wextra` |
| 警告をエラーに | `-Werror` か `COMPILE_WARNING_AS_ERROR ON` | 求めない |
| 守りのコンパイルオプション | `_FORTIFY_SOURCE=2` か `=3`、`-fstack-protector-strong` か `-all` | 求めない |
| 標準ライブラリの守り | `_GLIBCXX_ASSERTIONS` か、FAST・EXTENSIVE・DEBUG の段 | 求めない |
| サニタイザ | `-fsanitize=` に address と undefined の両方 | 求めない |
| 落とす値 | `-std=c++17` 以下、`-fno-stack-protector`、`-w`、`_FORTIFY_SOURCE=0`、`_LIBCPP_HARDENING_MODE_NONE` | `-std=c++17` 以下 |

読む設定は、差分の C++ のファイルから対象のディレクトリまで上って見つけた物と、差分に入った物です。ビルドの設定が複数あれば、合わせて 1 つとして読みます。compile_flags.txt は別に読みます。ビルドの設定が無いときは、FAIL ではなく WARN にします。

## 6. 許す注釈の形

許す注釈は `cpp-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。[new]・[キャスト]・[enum] の 3 つの決まりを許せます。理由の無い注釈は効きません。次の例は、C の部品に値を渡すときの書き方です。

```cpp
int* to_c_api() {
  return new int(1);  // cpp-check-ok: C の部品に渡し、向こうの free_value で解放するため
}
```

[using] と [オプション] には、許す注釈がありません。名前を修飾するか、設定の値を直します。

## 7. 範囲と道具

範囲は 2 つで、古いコードで検査が数百件鳴るのを避けるために、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

見るファイルは、C++ の 6 つの拡張子のファイルと、3 つのビルドの設定です。拡張子は .cpp・.cc・.cxx・.hpp・.hh・.hxx を指します。.h は C と C++ のどちらにも使うので、c のスキルの検査に任せます。対象から見た道筋に `fixtures`・`build`・`node_modules`・`.venv` などを含むファイルは見ません。

clang-tidy は PATH にあれば、差分の C++ のファイルごとに次の 3 つの規則で回します。対象のツリーに置かれた実行ファイルは動かしません。他人の PR を検査するとき、PR の中の物が動いてしまうからです。

| clang-tidy の規則 | 決まり |
|---|---|
| cppcoreguidelines-pro-bounds-array-to-pointer-decay | 4（I.13） |
| modernize-use-override | 6（C.128） |
| cppcoreguidelines-special-member-functions | 7（C.20、C.21） |

ビルドの記録の compile_commands.json か、compile_flags.txt が上にあれば、clang-tidy はそれを読みます。どちらも無いときは、`-- -std=c++20` を付けて回します。差分の範囲で FAIL になるのは、足した行に当たる指摘だけです。差分の外の指摘は、件数を INFO の 1 行で出します。道具が無ければ、その旨を INFO の 1 行で出します。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行で、最後は `RESULT: PASS|FAIL cpp-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行で終わります。外の道具を止めるときは、`CPP_CHECK_NO_TOOLS=1` を付けて回します。

## 8. 確かめた物と、確かめていない物

2 章の規則の番号と題は、2026-12-06 に C++ Core Guidelines の本文で確かめました。同じ日に、OpenSSF の手引きのオプションも確かめました。libc++ の守りの 4 つの段と `_GLIBCXX_ASSERTIONS` も、各ライブラリの文書で確かめています。clang-tidy の 3 つの規則の名前は、clang-tidy の規則の一覧で確かめました。確かめていない物は、次の表のとおりです。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| C++26 の守りの標準ライブラリの中身と、上の 2 つの設定との関係 | 調査報告書の出典 13 と 14 の要約だけで、本文を読んでいない | 出典 13 と 14 の本文と、C++26 の規格の案を読む |
| clang-tidy の出力の読み方 | 手元に clang-tidy が無い。自己試験は、決まった出力を返す代わりのスクリプトで確かめた | clang-tidy を入れて、完成例で回す |
| CMake の見本が CMake で動くか | 手元に cmake が無い。cpp-check の照合だけで確かめた | cmake を入れて、見本でビルドする |
| Linux でだけ足すオプション | 手元が macOS で、Linux で Makefile を回していない | Linux の GCC と Clang で `make` と `make test` を回す |
| GCC 14 の `-fhardened` が、どのオプションをまとめるか | 手引きの詳しい表を読んでいない | GCC の文書を読む。cpp-check は今、`-fhardened` を守りのオプションと見なさない |

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

- C++ Core Guidelines。https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines
- OpenSSF の手引き（2026-08-20 の版）。https://best.openssf.org/Compiler-Hardening-Guides/Compiler-Options-Hardening-Guide-for-C-and-C++
- libc++ の文書「Hardening Modes」。https://libcxx.llvm.org/Hardening.html
- libstdc++ の文書「Macros」。https://gcc.gnu.org/onlinedocs/libstdc++/manual/using_macros.html
- clang-tidy の規則の一覧。https://clang.llvm.org/extra/clang-tidy/checks/list.html
- 調査報告書の出典 13（Herb Sutter の、2026-03 の標準化の会議の報告）。本文は読んでいません
- 調査報告書の出典 14（ISO C++ の文書 P3081R2）。本文は読んでいません
