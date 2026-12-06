# ファジングの決まり（C と C++）

> **3 行でわかる要約**
> 1. 外の入力を読む C と C++ の関数に、ファジングを掛けるときの 5 つの決まりです。c と cpp の両方のスキルが、この 1 本を読みます。
> 2. 入口の欠けと種の置き場の欠けは WARN、サニタイザの無いファジングのビルドは FAIL です。c-check と cpp-check が見ます。
> 3. この Mac の clang には libFuzzer のライブラリが無く、ファジングそのものは回していません。回した物と回していない物は 6 節にあります。

## 1. 用語

ファジングの語は英語のまま広まっているので、先に意味をそろえます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| ファジング | でたらめな入力を大量に流し、落ちる所を探す試験 |
| libFuzzer | clang に付くファジングの道具。入口の関数に、入力を変えながら何度も渡す |
| 入口 | libFuzzer が呼ぶ関数 LLVMFuzzerTestOneInput。1 つの入口が、1 つの関数を試す |
| 種 | 入口に最初に渡す入力の集まり。英語では corpus（コーパス）と呼ぶ |
| 落ちた入力 | サニタイザか abort で止まった入力。libFuzzer は crash-<sha1> の名前で書き出す |
| 回し手 | 決まった入力のファイルを順に入口へ渡す、ふつうの main。libFuzzer が無くても動く |
| サニタイザ | 動かしながら記憶の誤りを止める仕組み。ASan（範囲外の読み書き）と UBSan（未定義の動作）を使う |
| 計装 | どこを通ったかを数える命令を、コンパイラが足すこと。libFuzzer はこれを見て入力を変える |

## 2. 5 つの決まり

決まりは 5 つで、調査報告書の付録 11-7 の案が元です。番号は C と C++ の 10 の決まりと分けるため、頭に F を付けました。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| F1 | 外の入力を読む関数ごとに、入口を 1 つ書く | libFuzzer の文書（狭い入口ほどよい）、OSS-Fuzz の文書（入口はリポジトリに置く） | c-check と cpp-check の [入口]（WARN） |
| F2 | ファジングのビルドには、サニタイザを一緒に付ける（-fsanitize=fuzzer,address,undefined） | libFuzzer の文書（ASan と UBSan と組む） | c-check と cpp-check の [設定]（FAIL） |
| F3 | 落ちた入力はリポジトリに残し、ふつうの試験として回し直す | OSS-Fuzz の文書（種を版の管理に置き、落ちた入力で足す）、libFuzzer の文書（ファイルを渡すと回し直しになる） | c-check と cpp-check の [置き場]（WARN）と人の確認 |
| F4 | CI（変更のたびに自動で回す仕組み）では、時間を区切って回す | libFuzzer の -max_total_time、ClusterFuzzLite の fuzz-seconds | 人の確認 |
| F5 | 手元で回せないときは、回していないと報告に書く | 社内の証拠の決まり（`.company/rules/evidence-and-safety.md`） | 人の確認 |

F1 の「狭い入口」は、libFuzzer の文書の勧めです。いくつもの形式を読む部品なら、形式ごとに入口を分けます。F3 の回し直しは、OSS-Fuzz の文書が「理想の組み込み」に挙げる形です。入口は試験の流れで回し、ファジングでなくてよいと書いています。

F4 の時間は、ClusterFuzzLite の文書の例に倣います。変更ごとの回し方の例が 600 秒、定期の回し方の例が 3600 秒です。文書は既定の値を書いていないので、雛形の Makefile は 60 秒を既定にし、`make fuzz FUZZ_SECONDS=600` で変えます。

## 3. 入口の書き方

入口は、libFuzzer の文書が決める形で書きます。どんな入力でも止まらず、速く、同じ入力には同じ動きをすることが条件です。

| 項目 | 決め | 出どころ |
|---|---|---|
| 形 | `int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)` | libFuzzer の文書 |
| 返り値 | ふだんは 0。-1 はその入力を種に足さない印で、ほかの値は使わない | libFuzzer の文書 |
| してはいけないこと | exit を呼ぶ。入力で動きを変える乱数や時刻を使う | libFuzzer の文書 |
| 置き場と名前 | fuzz/fuzz_<関数名>.c（C++ は .cpp）。種は fuzz/corpus/<関数名>/ | 社内の決め |
| 性質の確かめ | 関数が「読めた」と返したら、必ず成り立つ性質を確かめ、破れたら abort で止める | 社内の決め |
| C++ の入口 | extern "C" を付ける。受け取った直後に std::span で包み、ポインタのまま使わない | libFuzzer の文書、cpp の決まり 4 |
| C++ の例外 | 関数が決めた失敗の例外だけを捕まえる。ほかの例外は落ちた入力として残す | 社内の決め |

雛形は `../templates/fuzz/fuzz_target.c` と `../../cpp/templates/fuzz/fuzz_target.cpp` です。完成例は `../examples/fuzz/fuzz_cart_parse_line.c` と `../../cpp/examples/fuzz/fuzz_parse_kind.cpp` にあります。

C の完成例は、cart_parse_line に NUL で終わる文字列を渡します。そのため、受け取った大きさより 1 バイト多く確保して写します。長さを受け取る関数なら、data と size をそのまま渡します。

## 4. ビルドの 3 つの形

雛形の Makefile は、ファジングのビルドを 3 つの形に分けます。libFuzzer のライブラリが無い環境でも、上の 2 つは回ります。

| 命令 | すること | 付けるサニタイザ | ライブラリが無いとき |
|---|---|---|---|
| `make fuzz-check` | 入口と部品を、計装付きでコンパイルだけする（-fsanitize=fuzzer-no-link） | address と undefined | 回る |
| `make fuzz-regress` | 入口を回し手とつなぎ、種と落ちた入力を順に流す | address と undefined | 回る |
| `make fuzz` | libFuzzer で、入口ごとに FUZZ_SECONDS 秒回す | address と undefined | リンクで止まる |

fuzzer-no-link は、libFuzzer の文書が、自前の main を持つ大きなプロジェクト向けに書く指定です。計装だけを入れ、リンクのときに libFuzzer をつなぎません。雛形はこれを、入口が計装付きでコンパイルできるかの確かめに使います。

回し手は `../templates/fuzz/run_inputs.c` と `../../cpp/templates/fuzz/run_inputs.cpp` です。OSS-Fuzz の文書が勧める「入力を順に流す小さな回し手」の形で、1 MiB までのファイルを読みます。入力が 1 つも無いと FAIL を返すので、種の置き場の消えた状態も止まります。

`make fuzz` は、新しく見つけた入力をビルドの置き場に書きます。libFuzzer は、渡した種のディレクトリのうち最初の 1 つに書き足すからです。落ちた入力は、-artifact_prefix で fuzz/corpus/<関数名>/ に crash-<sha1> の名前で残ります。直したあと、その入力を種と一緒に commit します。次の `make fuzz-regress` から、ふつうの試験として回り続けます。

## 5. 検査の見方

検査は c-check と cpp-check の 3 つの札で、どれも差分の範囲で見ます。名前の規則は推し量りなので WARN にし、ビルドの指定の欠けだけを FAIL にしました。

| 札 | 鳴る形 | 鳴らない形 |
|---|---|---|
| [入口]（WARN） | 一番外で定義した関数の名前に parse・decode・deserialize・unmarshal・unpack の語があり、入口のどれもその関数を呼ばない | static の関数、C++ の無名の名前空間とクラスの中、宣言だけの行、tests と test と fuzz の下、理由の注釈 |
| [入口]（WARN） | 差分に入った fuzz の下に、入口の定義が 1 つも無い | 入口の定義がある fuzz |
| [置き場]（WARN） | 入口のある fuzz の下に、corpus のディレクトリが無いか、ファイルが 1 つも無い | corpus の下にファイルがある |
| [設定]（FAIL） | -fsanitize= に fuzzer か fuzzer-no-link があるビルドの指定に、address（か memory）と undefined が揃っていない | コメントの中の指定、変数を開くと揃う指定 |

名前の語の切り方は、`_` と大文字の境目です。cart_parse_line と parseKind は parse を含みますが、parser_init は parser なので含みません。read と load は、ファイルを読む関数の多くに付くので、鳴りすぎを避けて語から外しました。

[設定] は、Makefile と CMake の変数を開いてから見ます。Makefile の `NAME := 値` と `+=`、CMake の set の値を集め、`$(NAME)` と `${NAME}` を置き換えます。ほかの行で使う変数の代入の行は、使う行で見ます。ターゲットごとの変数（fuzz: CFLAGS += …）は、もとの変数に足した値で見ます。compile_flags.txt は 1 行 1 つのオプションなので、ファイル全体を 1 つの指定と見ます。memory を address の代わりに認めるのは、MSan が ASan と組めないからです。

外の入力を読まない関数に [入口] が鳴ったら、理由の注釈で黙らせます。C は `c-check-ok: <理由>`、C++ は `cpp-check-ok: <理由>` を、定義の行かすぐ上のコメントに書きます。

```c
/* c-check-ok: 自分で書いた表だけを読み、外の入力を読まない */
int parse_table_row(const char *text)
```

build.sh は読みません。ClusterFuzzLite と OSS-Fuzz がビルドに使うスクリプトです。サニタイザは $CFLAGS と $CXXFLAGS で外から渡るので、ファイルの中身では決まらないからです。

## 6. 手元で確かめたこと

2026-12-07 に、この Mac の Apple clang 21.0.0 で確かめました。外の道具は入れていません。

| 確かめたこと | 結果 |
|---|---|
| `clang -c -fsanitize=fuzzer-no-link,address,undefined` で入口をコンパイルする | 通った |
| `clang -fsanitize=fuzzer,address,undefined` でリンクする | libclang_rt.fuzzer_osx.a が無く、リンクで止まった |
| C の完成例の `make fuzz-check` と `make fuzz-regress` | 通った。種 4 つを流し、PASS run_inputs (4 inputs, 0 unreadable) |
| C++ の完成例の `make fuzz-check` と `make fuzz-regress` | 通った。種 3 つを流し、PASS run_inputs (3 inputs, 0 unreadable) |
| 回し手が、ASan の止めた入力で終了コードを 0 以外にするか | 範囲の外に書く入口で試し、ASan が止めて 0 以外になった |

`make fuzz` は回していません。libFuzzer で入力を変えながら回したことは、まだ一度もありません。そのため、完成例に crash-<sha1> の入力は無く、種は手で書いた入力だけです。報告では「ファジングは回していない。入口のコンパイルと種の回し直しだけを確かめた」と書きます（決まり F5）。

## 7. OpenSSF Scorecard の Fuzzing の検査

Scorecard は、OpenSSF のリポジトリの安全の採点です。その Fuzzing の検査は、C と C++ の入口そのものを数えません。2026-12-07 に、検査の説明の本文で確かめました。

| 見る物 | C と C++ で数えるか |
|---|---|
| リポジトリの名前が、OSS-Fuzz の一覧にある | 数える |
| ClusterFuzzLite が置いてある | 数える |
| 言語ごとのファジングの関数がある | 数えない。本文が挙げるのは Go と、Haskell・JavaScript・TypeScript・Erlang・C#・F# の性質の試験の道具 |

重さは Medium で、直し方には OSS-Fuzz への組み込みを挙げています。この採点を上げたいなら、入口のあとに ClusterFuzzLite も置きます。置くファイルは、ルートの .clusterfuzzlite の下の 3 つです。project.yaml と Dockerfile と build.sh です。project.yaml の language の値は、C と C++ なら c か c++ です。置くかどうかは CI と外のサービスに関わるので、依頼者の判断として返します。

## 8. c と cpp で 1 本にした理由

この文書は c のスキルに置き、cpp のスキルからも指します。決まりの 5 つと入口の形が、2 つの言語で同じだからです。2 本に分けると、片方だけを直して食い違うおそれがあります。

入口は C の名前で呼ばれる関数で、C++ でも extern "C" で同じ形に書きます。言語で違うのは、雛形と完成例と Makefile の変数の名前だけです。そこで、雛形と完成例はそれぞれのスキルに置き、違いは 3 節と 4 節の表に並べました。

## 9. 確かめていない物

規則の値と文の出どころは、10 節の 4 つの文書の本文で確かめました。次の 5 つは確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| libFuzzer で回したときの動き（新しい入力の数、落ちた入力の名前） | 手元にライブラリが無く、`make fuzz` がリンクで止まる | libFuzzer のある clang（Linux の LLVM など）で `make fuzz` を回す |
| GCC での入口のビルド | -fsanitize=fuzzer は clang の指定で、GCC は読まない | GCC で回すなら、回し手だけを使う形を別に決める |
| ClusterFuzzLite と OSS-Fuzz への組み込み | 外のサービスと CI に関わり、この段の範囲の外 | 依頼者の承認のあと、`.clusterfuzzlite` を置いて試す |
| 名前の規則の鳴りすぎと見落としの数 | 手元の C と C++ のファイルが見本だけで、実のプロジェクトで数えていない | 移した先のプロジェクトに `--all` を回し、WARN を数える |
| Scorecard の採点の式 | 検査の説明の本文に点の内訳が無い | Scorecard の実装を読む |

## 10. 出典

公開の文書から引きました。参照日はどれも 2026-12-07 です。

| 番号 | 題名 | 発行元 | URL |
|---|---|---|---|
| 1 | libFuzzer – a library for coverage-guided fuzz testing | LLVM Project | https://llvm.org/docs/LibFuzzer.html |
| 2 | Check Documentation（Fuzzing の節） | OpenSSF Scorecard | https://github.com/ossf/scorecard/blob/main/docs/checks.md |
| 3 | Ideal integration with OSS-Fuzz | Google OSS-Fuzz | https://google.github.io/oss-fuzz/advanced-topics/ideal-integration/ |
| 4 | ClusterFuzzLite の GitHub Actions と Build integration | Google ClusterFuzzLite | https://google.github.io/clusterfuzzlite/running-clusterfuzzlite/github-actions/ と https://google.github.io/clusterfuzzlite/build-integration/ |
