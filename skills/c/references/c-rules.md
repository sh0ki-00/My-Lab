# C の決まり

> **3 行でわかる要約**
> 1. C の 10 の決まりと、推すコンパイルのオプションの全文です。番号は CERT C（C の安全な書き方の標準）を指します。
> 2. 検査の c-check は、既定で git diff の足した行だけを見ます。ビルドの設定だけは、差分ではなく中身を読みます。
> 3. 道具は clang-tidy と cppcheck（どちらも C の静的検査の道具）です。入っていれば回し、無ければ字句の照合だけで判定します。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| CERT C | カーネギーメロン大学 SEI の、C の安全な書き方の標準。規則（Rule）と推奨（Recommendation）がある |
| 守りのコンパイルオプション | 穴を突かれにくい実行ファイルにする、コンパイラとリンカのオプション |
| _FORTIFY_SOURCE | 文字列と記憶の関数に、大きさの確かめを足す仕組み。最適化（-O1 以上）が無いと効かない |
| スタックの守り | 関数の戻り先の手前に番兵の値を置き、書きあふれを見つけたら止める仕組み |
| サニタイザ | 試験のときに、範囲外の読み書きや未定義の動作を見つけて止める仕組み。ASan と UBSan がある |
| 未定義の動作 | C の標準が結果を決めていない動作。符号つきの整数のあふれなどで、何が起きても誤りではない |
| 字句 | コードを、名前・数・文字列・記号の粒に分けたもの。コメントと文字列の中の語を、コードと取り違えない |
| compile_flags.txt | clangd（C の編集を助ける道具）と clang-tidy が読む、1 行 1 つのオプションの一覧 |

## 2. 10 の決まり

決まりは 10 個で、調査報告書の 11-4 節の表が元です。「種類」の列は、CERT C の中で規則か推奨かを示します。

| # | 決まり | 出どころ | 種類 | 検査 |
|---|---|---|---|---|
| 1 | 警告を最も高い段にし、エラーとして扱う（-Wall -Wextra -Werror ほか） | MSC00-C、OpenSSF の手引き | 推奨 | c-check の [オプション] |
| 2 | 守りのコンパイルオプションを付けてビルドする（スタックの守り、_FORTIFY_SOURCE ほか） | OpenSSF の手引き | — | c-check の [オプション] |
| 3 | 試験は、サニタイザを付けて回す（-fsanitize=address,undefined） | OpenSSF の手引き | — | c-check の [オプション] |
| 4 | gets・strcpy・strcat・sprintf・vsprintf を使わない。長さを渡す関数にする | STR31-C、MSC24-C | 規則、推奨 | c-check の [禁止の関数] |
| 5 | malloc・calloc・realloc・fopen・read・write の返り値を捨てない | ERR33-C、POS54-C | 規則 | c-check の [返り値] |
| 6 | 確保する大きさの掛け算は、あふれを確かめる。malloc は calloc にする | INT30-C、MEM35-C | 規則 | c-check の [大きさ]（WARN） |
| 7 | 整数は幅の決まった型（stdint.h）と size_t で書き、符号の違う型を混ぜて変換しない | INT31-C | 規則 | 人の確認と -Wconversion |
| 8 | 変数は宣言の行で初期化する | EXP33-C | 規則 | clang-tidy（入っていれば） |
| 9 | 書式の文字列に、外の値をそのまま渡さない | FIO30-C | 規則 | c-check の [書式] |
| 10 | ファイルの中だけで使う関数は static にする | 社内の決め | — | 人の確認 |

規則の題は、次のとおりです。どれも 2026-12-06 に CERT C の本文で確かめました。

| 番号 | 題 |
|---|---|
| MSC00-C | Compile cleanly at high warning levels |
| STR31-C | Guarantee that storage for strings has sufficient space for character data and the null terminator |
| MSC24-C | Do not use deprecated or obsolescent functions |
| ERR33-C | Detect and handle standard library errors |
| POS54-C | Detect and handle POSIX library errors |
| INT30-C | Ensure that unsigned integer operations do not wrap |
| MEM35-C | Allocate sufficient memory for an object |
| INT31-C | Ensure that integer conversions do not result in lost or misinterpreted data |
| EXP33-C | Do not read uninitialized memory |
| FIO30-C | Exclude user input from format strings |

決まり 4 の vsprintf は、調査報告書の表に後から足しました。sprintf と同じく、書き込む先の長さを受け取らないからです。gets は C11 で標準から外れました。MSC24-C は、gets を外れた関数に、ほかの 4 つを確かめの無い古い関数に挙げています。

決まり 5 の出どころは 2 つに分けました。ERR33-C の表は C の標準の関数だけで、malloc・calloc・realloc・fopen が載っています。read と write は POSIX（UNIX の関数の決まり）の関数で、ERR33-C の表にはありません。POSIX の関数の誤りは、POS54-C が扱います。ただ、POS54-C の本文も read と write を名指ししていません。この 2 つを検査に入れたのは、社内の決めです。

ファジングの 5 つの決まり（F1〜F5）は、別の文書 `fuzzing.md` にまとめました。C と C++ で同じ決まりなので、cpp のスキルもその 1 本を読みます。

## 3. 推すオプション

推すオプションは、OpenSSF の手引き（2026-08-20 版）から選びました。手引きの名前は、出典の節にあります。compile_flags.txt の全文を次に置きます。同じ中身が、雛形 `../templates/compile_flags.txt` と完成例 `../examples/compile_flags.txt` にもあります。3 か所の一致は、c-check の自己試験が確かめます。

```text
-std=c17
-Isrc
-Wall
-Wextra
-Werror
-Wformat
-Wformat=2
-Wconversion
-Wimplicit-fallthrough
-Werror=format-security
-O2
-U_FORTIFY_SOURCE
-D_FORTIFY_SOURCE=3
-fstack-protector-strong
-fstrict-flex-arrays=3
```

ビルドの全部は、雛形 `../templates/Makefile` にあります。本番の形と試験の形でオプションを分け、Linux だけで付けるオプションは `ifeq` で分けています。オプションごとの理由は、次の表のとおりです。

| オプション | 理由 | 出どころ |
|---|---|---|
| -Wall -Wextra | 決まり 1。手引きの表 1 は 2 つを並べて推す。-Wextra は手引きの短い一覧には無い | MSC00-C、OpenSSF |
| -Werror | 決まり 1。手引きは、開発のときに付け、ソースを配る版では外すと勧める。雛形は `make WERROR=` で外せる | OpenSSF |
| -Wformat -Wformat=2 -Werror=format-security | 決まり 9。Clang の -Wformat=2 は -Wformat を含まないので、両方を書く | OpenSSF、FIO30-C |
| -Wconversion | 決まり 7。値の変わる暗黙の変換を警告にする | OpenSSF、INT31-C |
| -Wimplicit-fallthrough | switch の break の書き忘れを警告にする | OpenSSF |
| -O2 と -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 | 決まり 2。-O1 以上が要り、-O2 を推す。先に -U で、配布元の既定の段を消す | OpenSSF |
| -fstack-protector-strong | 決まり 2。スタックの書きあふれを、番兵の値で見つける | OpenSSF |
| -fstrict-flex-arrays=3 | 構造体の末尾の `[]` だけを長さの変わる配列と見て、大きさの確かめを効かせる | OpenSSF |
| -fstack-clash-protection、-fPIE と -pie、-Wl,-z,relro と -Wl,-z,now、-Wl,-z,noexecstack | 決まり 2。Linux の GNU ld で付ける。macOS の ld は -z を読めず、PIE は既定で付く | OpenSSF |
| -fcf-protection=full（x86_64）、-mbranch-protection=standard（aarch64） | 飛び先の書き換えを、CPU の仕組みで止める | OpenSSF |
| -fno-delete-null-pointer-checks -fno-strict-overflow -fno-strict-aliasing -ftrivial-auto-var-init=zero | 本番の形だけに付ける。未定義の動作を当てにした最適化を止め、初期化を忘れた変数を 0 にする | OpenSSF |
| -fsanitize=address,undefined -fno-sanitize-recover=all | 決まり 3。試験の形だけに付ける。手引きは、本番の守りにサニタイザを使わないと書く | OpenSSF |
| 試験の形での -U_FORTIFY_SOURCE | ASan は _FORTIFY_SOURCE=3 と組むと見逃しが出ると、手引きが書いている | OpenSSF |

C++ の守りの設定（`-D_GLIBCXX_ASSERTIONS` など）は、cpp のスキルが受け持ちます。

## 4. ビルドの設定の読み方

c-check は、ビルドの設定を差分ではなく中身で読みます。読むのは、差分の .c と .h のファイルの置き場から、対象のディレクトリまで上にたどった設定です。設定そのものが差分にあるときも読みます。読み方の決めは次の 6 つで、どれも社内の決めです。

- Makefile と CMakeLists.txt は、上にたどった物の中身を足し合わせて 1 組と見る。上の階が警告を決め、下の階がプログラムを作る形があるからです。
- `#` から行の終わりまでは、コメントとして消してから読む。引用符の中の `#` は残します。
- 次の 4 つのどれかが欠けたら FAIL にする。警告の 3 つ、_FORTIFY_SOURCE、スタックの守り、サニタイザの 2 つです。
- _FORTIFY_SOURCE があって最適化が無ければ FAIL にする。最適化と見る物は、この節の後ろの表に並べました。
- 守りを外すオプションは FAIL にする。-fno-stack-protector と -D_FORTIFY_SOURCE=0 と -Wno-error です。
- 推す警告の欠けは WARN にする。Linux で付ける守りの欠けと、_FORTIFY_SOURCE=2 も WARN です。

compile_flags.txt は、警告と _FORTIFY_SOURCE とスタックの守りだけを見ます。リンクのオプションとサニタイザは、Makefile か CMakeLists.txt で決めるからです。呼ぶだけの Makefile は、差分の C のファイルから来たときだけ見ます。呼ぶだけとは、`$(MAKE) -C src` のように、コンパイルのオプションを 1 つも書いていない物です。

| 分け | 中身 |
|---|---|
| 警告の 3 つ | -Wall、-Wextra、-Werror |
| 推す警告 | -Wformat=2、-Wconversion、-Wimplicit-fallthrough |
| スタックの守り | -fstack-protector-strong か -fstack-protector-all |
| サニタイザの 2 つ | -fsanitize= の address と undefined |
| 最適化と見る物 | -O、-O1〜-O3、-Os、-Oz、-Og、-Ofast。CMake の CMAKE_BUILD_TYPE の Release、RelWithDebInfo、MinSizeRel |

置き場の様子ごとの結果は、次の表のとおりです。

| 置き場の様子 | 結果 |
|---|---|
| Makefile か CMakeLists.txt があり、決まりを満たす | PASS |
| compile_flags.txt だけがある | 警告と守りを見る。サニタイザは見ない |
| どれも無い | WARN（雛形を写すよう出す） |
| 呼ぶだけの Makefile が差分にある | 見ない |

## 5. 字句の照合の決まり

c-check は、C のコードを字句に分けて読みます。コメントと文字列の中の `strcpy(a, b)` では落ちません。`dev->read(…)` のようなメンバーの呼び出しも、標準の関数と見ません。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [禁止の関数] | gets・strcpy・strcat・sprintf・vsprintf の呼び出し | コメントと文字列の中の語、`obj.strcpy(…)` |
| [返り値] | 文の頭で `malloc(n);` と呼んで捨てる。`(void)fopen(…);` も捨てたと見る | `p = malloc(n);`、`if (write(…) < 0)`、`return fopen(…);` |
| [返り値]（WARN） | `p = realloc(p, n);`（失敗すると元の領域を失う） | `q = realloc(p, n);` と受けて確かめる |
| [大きさ]（WARN） | `malloc(n * size)`、`realloc(p, n * sizeof *p)` | `calloc(n, size)`、`malloc(sizeof *p)`、`malloc(len + 1)` |
| [書式] | `printf(msg)`、`fprintf(stderr, msg)`、`snprintf(b, n, msg)` | `printf("%s", msg)`、`"%" PRIu64 "\n"` の連結、`_("…")` で包んだ文字 |

[返り値] の「文の頭」は、直前が `;`・`{`・`}`・`else`・`do` か、`if`・`while`・`for`・`switch` の条件の閉じ括弧の所です。[書式] が見るのは、printf の類の 7 つの関数の、書式の位置です。7 つは printf・fprintf・dprintf・sprintf・snprintf・asprintf・syslog を指します。vprintf の類は見ません。`va_list` を受け取る包みの関数で、書式を引数で受けるのが普通の書き方だからです。包みの関数には format の属性を付け、-Wformat=2 に確かめさせます。

## 6. 許す注釈の形

許す注釈は `c-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。`//` と `/* */` のどちらでも効きます。注釈で許せる決まりは 3 つで、[返り値]・[大きさ]・[書式] です。理由の無い注釈は効きません。次の例は、掛け算のあふれを先に確かめたときの書き方です。

```c
if (*capacity > SIZE_MAX / GROWTH / sizeof **items) {
    return CART_ERR_OVERFLOW;
}
/* c-check-ok: 上の if で、この掛け算が SIZE_MAX を超えないと確かめた */
cart_item *grown = realloc(*items, next_capacity * sizeof **items);
```

[禁止の関数] と [オプション] には、許す注釈がありません。長さを渡す関数に替えるか、ビルドの設定を直します。

## 7. 範囲と道具

範囲は 2 つで、古いコードで検査が数百件鳴るのを避けるために、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

どちらの範囲でも、対象から見た道筋に `fixtures` を含むファイルは見ません。試験の材料で、わざと決まりを破った負例を置くからです。`.venv`・`node_modules`・`build`・`dist` の下も見ません。

道具は 2 つで、差分か全体に .c のファイルがあるときだけ、PATH から探して回します。対象のツリーにある実行ファイルは動かしません。他人の PR を検査するとき、PR の中の物が動いてしまうからです。

| 道具 | 回し方 |
|---|---|
| clang-tidy | `clang-tidy --quiet --config=<下の一覧> <.c のファイル>`。決まりは検査が渡すので、プロジェクトの .clang-tidy は読まない。compile_flags.txt と compile_commands.json は、引数が全部安全と分かっている形のときだけ回す。どちらも無ければ、最後に `--` を付ける |
| cppcheck | `cppcheck --quiet --enable=warning,portability --inline-suppr --template=… <.c のファイル>` |

clang-tidy の既定の一覧は、次の表の 4 つの組です。決まり 8 の初期化の欠けは、表の最後の組が拾います。

| 組 | 拾う物 |
|---|---|
| cert-* | CERT C の規則に当たる指摘 |
| bugprone-* | 誤りになりやすい書き方。引数の並びの指摘（easily-swappable-parameters）だけは、数が多いので外す |
| clang-analyzer-security.* | 安全に関わる、流れを追った解析 |
| cppcoreguidelines-init-variables | 宣言の行で初期化していない変数 |

差分の範囲で FAIL になるのは、足した行に当たる指摘だけです。差分の外の指摘は、件数を INFO の 1 行で出します。道具が無ければ、その旨を INFO の 1 行で出したうえで、字句の照合だけで判定します。`C_CHECK_NO_TOOLS=1` で、道具を回すのを止められます。

出力の形は、次の囲みのとおりです。FAIL・WARN・INFO の行が並び、最後の RESULT の行で数を出します。

```text
FAIL <ファイル>:<行> [<決まり>] <直し方>
WARN <ファイル>:<行> [<決まり>] <直し方>
INFO [道具] clang-tidy・cppcheck が入っていない。…
RESULT: PASS|FAIL c-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)
```

## 8. 確かめた物と、確かめていない物

規則の番号と題は、2026-12-06 に CERT C の本文で確かめました。オプションの値と、それぞれが使える GCC と Clang の版も、同じ日に OpenSSF の手引きで確かめました。次の 4 つは確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| clang-tidy と cppcheck の出力の形と、指摘の数 | 手元に 2 つの道具が無い。自己試験は、決まった出力を返す代わりのスクリプトで確かめる | 道具を入れて、完成例に回す |
| 雛形の Makefile の、Linux だけのオプション | 手元は macOS で、Linux の分岐を通していない | Linux の GCC か Clang で `make` と `make test` を回す |
| GCC での雛形のビルド | 手元の gcc は Apple の clang の別名で、GNU の GCC ではない | GCC 12 以上で `make CC=gcc` を回す |
| 手引きの「-Wextra を推す」の細かい書きぶり | 手引きの本文は長く、要約の道具で読んだ。表 1 に並ぶことだけを確かめた | 手引きの表 1 を開いて読む |

完成例は、この Mac の Apple clang 21 で、本番の形と試験の形の両方をビルドして動かしました。結果は `../examples/c-example.md` の 3 節にあります。

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

- SEI CERT C Coding Standard。https://cmu-sei.github.io/secure-coding-standards/sei-cert-c-coding-standard/ （旧 https://wiki.sei.cmu.edu/confluence/display/c/ から移った）
- OpenSSF の手引き（2026-08-20 版）。題は「Compiler Options Hardening Guide for C and C++」です。
  https://best.openssf.org/Compiler-Hardening-Guides/Compiler-Options-Hardening-Guide-for-C-and-C++
