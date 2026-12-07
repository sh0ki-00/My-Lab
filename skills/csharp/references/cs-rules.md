# C# の決まり

> **3 行でわかる要約**
> 1. C# の 18 の決まりと、型の使い方 6 つ、推す設定の全文、C# の版による切り替えをまとめた文書です。
> 2. 検査の csharp-check は、既定で git diff の足した行だけを見ます。プロジェクトの設定は、差分ではなく中身を読みます。
> 3. 決まり 1〜11 と 14 は検査が行の形か設定で拾い、12 と 13 は crypto-check が拾います。15〜18 は、設定で解析器（アナライザー）の警告に上げて任せます。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| .NET の SDK | .NET の開発に使う道具の一式。ビルドの命令 `dotnet` と解析器が入っている |
| 解析器 | アナライザー。ビルドのときにコードを読み、誤りを警告する道具。規則に CA2200 のような番号が付く |
| SDK の外 | .NET の SDK に入っていない解析器。VSTHRD（vs-threading）、S（SonarAnalyzer）、SA（StyleCop）の番号 |
| nullable 参照型 | null を入れてよい型（`string?`）と、入れない型（`string`）を分けて書く仕組み。設定で有効にする |
| MSBuild | .NET のビルドの仕組み。`.csproj` と `Directory.Build.props` を読む |
| Directory.Build.props | 上の階層に置くと、下のプロジェクト全部が読むビルドの設定 |
| 字句 | コードを、語・記号・文字列・コメントに切り分けたもの。検査は文字列とコメントの中を読み飛ばす |
| ロックファイル | 依存するパッケージの版を固定した記録。NuGet では packages.lock.json |

## 2. 18 の決まり

決まりは 18 個です。1〜11 と 14 は csharp-check が行の形か設定で拾い、12 と 13 は crypto-check が拾います。15〜18 は型の解決が要るので、解析器に任せます。「解析器の規則」の列は、同じ誤りを見る規則の番号です。

| # | 決まり | 止める失敗 | 解析器とコンパイラの規則 | 検査 |
|---|---|---|---|---|
| 1 | `<Nullable>enable</Nullable>` を置く。`#nullable disable` と、null でないと言い張る `!` を足さない | null の参照で落ちる | CS8602 ほか | [設定] と [nullable] |
| 2 | `async void` を書かない（イベントの処理だけは別） | 例外でプロセスが落ちる | SDK の外（VSTHRD100） | [async-void] |
| 3 | Task を `.Result`・`.Wait()`・`.GetAwaiter().GetResult()` で待たない | スレッドが足りなくなる | CA1849 | [同期の待ち] |
| 4 | `new HttpClient()` を呼び出しごとに作らない | ソケットが足りなくなる | SDK の外（S6962） | [HttpClient]（WARN） |
| 5 | `throw ex;` と空の `catch` を書かない。`catch (Exception)` は投げ直す | スタックトレースが消え、失敗が隠れる | CA2200、CA1031 | [例外] |
| 6 | 文字列の比較に `StringComparison` を、変換に `CultureInfo` を書く | OS の言語で結果が変わる | CA1310、CA1305 | [文化]（WARN） |
| 7 | 時刻は `DateTime.Now` でなく、`DateTimeOffset` と `TimeProvider` で取る | 時差でずれる。試験で時刻を止められない | SDK の外（S6354） | [時刻]（WARN） |
| 8 | `BinaryFormatter` と、`None` 以外の `TypeNameHandling` を使わない | 読んだデータでコードが動く | SYSLIB0011、CA2326 | [逆シリアル化] |
| 9 | XML は DTD を止めて読む | 外部実体でファイルが漏れる | CA3075 | [XML] |
| 10 | 外の値を命令の文字列に混ぜず、`ArgumentList` で渡す。シェルを通さない | 命令のインジェクション | CA3006 | [命令] |
| 11 | SQL を連結と補間で組まず、引数（パラメーター）で渡す | SQL インジェクション | CA2100、CA3001 | [SQL] |
| 12 | MD5・SHA-1・DES と、鍵を作る `System.Random` を使わない | 偽造と、推測できる鍵 | CA5350、CA5351、CA5394 | crypto-check |
| 13 | 証明書の検証を切らない | 通信の盗み見と書き換え | CA5359 | crypto-check |
| 14 | 警告を黙らせるときは、番号と理由を書く | 本物の警告が隠れる | SDK の外（SA1404） | [黙らせ] |
| 15 | 捨てる物は `using` で持つ | 接続やファイルが残る | CA2000 | 解析器（設定で警告にする） |
| 16 | `CancellationToken` を受けたら、先へ渡す | 止めた処理が走り続ける | CA2016 | 解析器（設定で警告にする） |
| 17 | `ValueTask` を 2 度待たない | 壊れた結果を読む | CA2012 | 解析器（設定で警告にする） |
| 18 | 単純な `enum` に値 0 を置く | 初期値が、名前の無い値になる | CA1008 | 解析器（設定で警告にする） |

規則の番号と名前は、出典の節に挙げた公開の文書で確かめました。解析器は .NET の SDK に入っていますが、既定では多くの規則が警告になりません。表の CA の規則のうち、既定で警告になるのは CA2200 だけでした。そこで、4 節の Directory.Build.props と .editorconfig で警告に上げます。

## 3. 型の使い方

型の仕組み（record・required・struct・switch 式・名前・集まり）の使い方を、6 つの決まりにしました。出どころは Microsoft の型の文書で、版は C# の版の文書で確かめました。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| T1 | 値を運ぶだけの型は `record` で書き、プロパティを変えられない形にする（C# 9 から） | `record` の文書 | 人の確認 |
| T2 | 必ず要るプロパティに `required` を付ける（C# 11 から） | `required` の文書 | 人の確認 |
| T3 | `struct` は、1 つの値を表す・16 バイト未満・変えない・ボックス化が少ない、の 4 つに全部当たるときだけ使う | class と struct の選び方 | 人の確認 |
| T4 | `switch` 式の網羅の警告（CS8509・CS8524）を黙らせない | パターンの警告の文書 | [黙らせ] |
| T5 | 型と公開の物は PascalCase、引数と局所変数は camelCase、private のフィールドは `_camelCase` で書く | 名前の決まりの文書 | 人の確認 |
| T6 | 公開の物に `List<T>` を出さず、集まりのプロパティを読み取り専用にする | 集まりの設計の文書（CA1002・CA2227） | 解析器（設定で警告にする） |

## 4. 推す設定

推す設定は、ビルドの設定を 1 か所に集める `Directory.Build.props` に書きます。同じ中身が、雛形 `../templates/Directory.Build.props` と完成例 `../examples/Directory.Build.props` にあります。2 か所の一致は、評価の `run.sh` が確かめます。

```xml
<Project>
  <PropertyGroup>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <AnalysisLevel>latest-recommended</AnalysisLevel>
    <AnalysisModeSecurity>All</AnalysisModeSecurity>
    <EnforceCodeStyleInBuild>true</EnforceCodeStyleInBuild>
    <RestorePackagesWithLockFile>true</RestorePackagesWithLockFile>
  </PropertyGroup>
</Project>
```

設定ごとの理由は、次の表のとおりです。

| 設定 | 理由 | 検査 |
|---|---|---|
| Nullable | 決まり 1。null を許す型と許さない型を分ける | [設定]（無いか、enable でなければ FAIL） |
| TreatWarningsAsErrors | 警告を残したままビルドが通らないようにする | [設定]（無いか、true でなければ WARN） |
| AnalysisLevel と AnalysisModeSecurity | 解析器の段を決め、守りの規則を全部入れる | [設定]（AnalysisLevel が無ければ WARN） |
| EnforceCodeStyleInBuild | `.editorconfig` の書き方の規則も、ビルドで見る | 人の確認 |
| RestorePackagesWithLockFile | 依存の版をロックファイルで固定する | [設定]（依存があり、ロックが無ければ WARN） |

`global.json` は使う SDK の版を固定し、`.editorconfig` は解析器の規則ごとの重さを決めるもので、どちらも雛形が `../templates/` にあります。

## 5. 設定の読み方

csharp-check は、差分の `.cs` と `.csproj` から上って見つけた設定を、中身で読みます。差分に設定のファイルがあれば、その置き場より下の `.csproj` を 200 個まで読みます。読むファイルは次の 6 つと、`.csproj` そのものです。

| ファイル | 読む物 | 落とす物 |
|---|---|---|
| `Directory.Build.props` と `.csproj` | 4 節の設定とパッケージの版 | Nullable の欠けと `*` の版は FAIL。TreatWarningsAsErrors・AnalysisLevel・ロックの欠けは WARN で、ほかの設定は見ない |
| `Directory.Packages.props` | パッケージの版 | `*` で浮かせた版は FAIL |
| `global.json` | `sdk.version` と `rollForward` | ファイルか `sdk.version` が無ければ WARN。`latestMajor` と `disable` も WARN。JSON として読めなければ FAIL |
| `nuget.config` | パッケージの置き場 | `http://` の置き場は FAIL |
| packages.lock.json | あるかどうか | 依存があって、ロックファイルも RestorePackagesWithLockFile の設定も無ければ WARN |
| `.editorconfig` | 規則ごとの重さ | 事故を止める規則（決まり 1〜3・8〜13 と T4 の規則、決まり 5 の CA2200）を none などで黙らせたら FAIL |

XML は、構文木で読みます。`.csproj` と `Directory.Build.props` に `<!DOCTYPE` か `<!ENTITY` の宣言があれば、外の実体を検査に読ませないよう、読まずに FAIL にします。XML として読めないときも FAIL です。`nuget.config` は正規表現で読み、`Directory.Packages.props` は読めなければ版を見ずに通します。

dotnet build と dotnet format は回しません。回さないのは、MSBuild の設定がビルドのときにコードを動かせるからです。他人の PR を検査すると、PR の中のコードが手元で動きます。その旨を INFO の 1 行で出し、手元で回すかは人が決めます。

## 6. C# の版による切り替え

.NET の系統ごとに、使える C# の版が違います。検査は `<TargetFramework>` と `<LangVersion>` を読み、古い系統では決まりの一部を外します。

| 系統 | 既定の C# | 外す決まり | 検査のふるまい |
|---|---|---|---|
| .NET Core 3.x と .NET 5 以降（`net8.0` など、点のある名前） | 系統ごとの既定（.NET 10 は 14） | 無い | 全部の決まりを掛ける |
| .NET Framework 4.8.1（`net481` など、点の無い名前） | 7.3 | 決まり 1（nullable 参照型は C# 8 から）と T1・T2 | Nullable の欠けを FAIL にせず、INFO の 1 行にする |
| .NET Standard（`netstandard2.0` など）と .NET Core 1〜2 | 7.3 | 決まり 1 と T1・T2 | .NET Framework と同じ |
| Unity 6.3 | 9.0 | T2（`required` は C# 11 から） | 検査は Unity を見分けないので、人が版を見て外す |

`<LangVersion>` に 8 以上か `latest`・`latestMajor`・`preview` が書いてあれば、古い系統でも決まり 1 を掛けます。`default` は系統の既定の版なので、古い系統では外したままです。

`<TargetFrameworks>` に古い系統が 1 つでも混じれば（`net8.0;netstandard2.0` など）、Nullable の欠けを FAIL にしません。[nullable] の行の検査（`!` と `#nullable disable`）は、古い系統でも外しません。外すのは [設定] の Nullable の欠けだけです。

## 7. 字句の照合の決まり

csharp-check は、文字列とコメントの中身を空白に替えてから読みます。逐語（`@"…"`）、補間（`$"…"`）、生の文字列（3 つ以上の引用符）も読み飛ばします。字句の部品は `../scripts/cs_common.py` で、aspnet-check と efcore-check も同じ部品を読みます。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [nullable] | `#nullable disable`、`s!.Length`、`= null!;` | `s != null`、`!string.IsNullOrEmpty(s)` |
| [async-void] | `async void Save()` | 引数に `EventArgs` のある `async void OnClick(object? sender, EventArgs e)` |
| [同期の待ち] | `task.Result`、`task.Wait()`、`.GetAwaiter().GetResult()` | `await task`、名前の一部（`ResultText`） |
| [例外] | 空の `catch`、`throw error;`、投げ直さない `catch (Exception)` | `throw;`、型を絞った `catch (IOException)`、`when` の付いた catch |
| [文化] | `s.StartsWith("ab")`、`s.ToUpper()`、`int.Parse(s)`（WARN） | `StringComparison.Ordinal` を渡す、文字（`'a'`）で比べる |
| [SQL] | SQL の語を含む文字列の補間と `+` の連結 | `@id` の引数、EF Core の `FromSql($"…")`（穴を引数にして送る） |
| [命令] | `Arguments` と `Process.Start` の補間と連結、シェル（`/bin/sh`、`cmd.exe`）の起動 | `ArgumentList.Add(…)` |
| [黙らせ] | 理由の無い `#pragma warning disable`、Justification の無い `SuppressMessage`、CS8509・CS8524 の黙らせ | 同じ行の `//` の後ろに理由がある `#pragma`、Justification つきの `SuppressMessage`、`csharp-check-ok:` の注釈つきの行（CS8509・CS8524 も、この 2 つは通る） |

許す注釈は `csharp-check-ok: <理由>` の形で、同じ行のコメントか、すぐ上のコメントだけの行に書きます。理由の無い注釈は効きません。試験の決まりは `cs-tests.md` にあり、同じ検査が見ます。

## 8. 範囲

既定は差分の行だけです。古いコードで検査が数百件鳴るのを避けるためです。比べる先として、`--base` で渡したブランチ（既定で main。手元に無ければ origin/<名前>）と HEAD の分岐点を使います。commit 前の変更と、git に入っていない新しいファイルも含めます。
`--all` はディレクトリの全部の行を見て、git の外でも動きます。既定の差分のまま git の外で回すか、比べる先のブランチが無いときは、[base] の FAIL になります。

どちらの範囲でも、途中のディレクトリの名前が `fixtures`・`bin`・`obj`・`packages`・`.git`・`.vs`・`node_modules`・`TestResults`・`artifacts` と一致するファイルは見ません。出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行で、最後は `RESULT:` の行です。

## 9. 確かめていない物

この文書を書いた環境に `dotnet` が無かったので、推す設定でビルドを回していません。確かめていない物は次の 5 つです。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 推す設定で、警告がどれだけ増えるか | `dotnet` が無い | 対象のプロジェクトに雛形を置き、`dotnet build` を回す |
| `latest-recommended` が警告に上げる規則の一覧 | SDK の中にあり、Web で読めない | SDK の `analyzers` の中の設定の一覧を読む |
| 検査が誤って鳴る数 | 実のプロジェクトで回していない | 対象のプロジェクトで `--all` を回し、誤りの例を評価に足す |
| 親の `Directory.Build.props` を Import する構成 | 検査はいちばん近い `Directory.Build.props` を 1 つだけ読むので、親にある Nullable を見落とし、誤って FAIL にしうる | Import する構成の例を評価に足し、読み方を直す |
| 表の CA の規則のうち、既定で警告になるのが CA2200 だけであること | 規則ごとの既定の重さを、1 つずつ照合していない | 規則ごとのページの既定の重さを読む |

## 10. 出典

公開の文書から引きました。参照日はどれも 2026-12-07 です。

- コード解析の概要と CA の規則のページ（Microsoft）。https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/overview
- コンパイラの設定（Nullable）。https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-options/language
- C# の版の決まり。https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/language-versioning
- 型の文書（record）。https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/builtin-types/record
- class と struct の選び方。https://learn.microsoft.com/en-us/dotnet/standard/design-guidelines/choosing-between-class-and-struct
- VSTHRD100 の規則のページ。https://github.com/microsoft/vs-threading/blob/main/docfx/analyzers/VSTHRD100.md
- S6962 と S6354 の規則の情報。https://github.com/SonarSource/sonar-dotnet/tree/master/analyzers/rspec/cs
- SA1404 の規則のページ。https://github.com/DotNetAnalyzers/StyleCopAnalyzers/blob/master/documentation/SA1404.md
- SYSLIB0011 の文書。https://learn.microsoft.com/en-us/dotnet/fundamentals/syslib-diagnostics/syslib0011
- Unity 6.3 の C# コンパイラ。https://docs.unity3d.com/6000.3/Documentation/Manual/csharp-compiler.html
