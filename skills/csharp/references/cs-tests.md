# C# の試験の決まり

> **3 行でわかる要約**
> 1. xUnit・NUnit・MSTest で書く試験の 9 の決まりと、足す前に確かめる試験のライブラリの注意をまとめた文書です。
> 2. 9 個のうち 8 個は、csharp-check が行の形か設定の中身で拾います。ただし決まり 7 で拾うのは SQLite のメモリーの DB だけで、決まり 1（動かす操作を 1 つに絞る）は人が見ます。
> 3. 試験の手順そのもの（落ちる試験を先に書く）は tdd のスキルが受け持ち、この文書は C# の書き方だけを受け持ちます。

## 1. 用語

この文書で使う試験の語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| 試験のフレームワーク | 試験を書いて回す部品。xUnit・NUnit・MSTest の 3 つ |
| Fact と Theory | xUnit の試験の属性。Theory は、例の行（InlineData）ごとに同じ試験を回す |
| TimeProvider | .NET の時刻の取り口。試験では偽物（FakeTimeProvider）に替えて、時刻を進める |
| WebApplicationFactory | ASP.NET Core のアプリを、試験の中で丸ごと立てる部品 |
| InMemory | EF Core の、メモリーの中だけで動く DB の代わり。トランザクションと生の SQL が効かない |
| Microsoft.Testing.Platform | 新しい試験の走らせ方。古い走らせ方は VSTest |

## 2. 9 の決まり

決まりは 9 個です。「解析器の規則」は、試験のフレームワークが配る解析器のうち、同じ誤りを見る規則の番号です。

| # | 決まり | 止める失敗 | 解析器の規則 | 検査 |
|---|---|---|---|---|
| 1 | 1 つの試験で、動かす操作は 1 つにする | 落ちた理由が読めない | 無い | 人の確認 |
| 2 | 試験に `if`・`for`・`foreach`・`while`・`switch` を書かない | 試験そのものの誤り | 無い | [試験の分岐] |
| 3 | `async void` の試験を書かない | 例外と完了の見落とし | xUnit1048、NUnit1012、MSTEST0003 | [async-void] |
| 4 | `Thread.Sleep`・`Task.Delay`・`.Result`・`.Wait()` を書かず、時刻は `TimeProvider` で進める | 遅い試験と、時々落ちる試験 | xUnit1031、MSTEST0067 | [試験の待ち] と [同期の待ち] |
| 5 | 順序と共有の状態と、種の無い乱数に頼らない | 並べて回すと時々落ちる | 無い | [試験の乱数]（FAIL）、[試験の共有]（WARN） |
| 6 | 飛ばす試験には理由を書く | 止めたまま忘れる | MSTEST0066。xUnit1004 は理由があっても鳴るので、黙らせる番号には使わない | [飛ばす理由] |
| 7 | 統合の試験は、`WebApplicationFactory` と本物と同じ DB で書く | 本番でだけ落ちる問い合わせ | 無い | [統合の試験]（WARN） |
| 8 | EF Core の InMemory を、本物の DB の代わりにしない | トランザクションと生の SQL が効かないまま通る | 無い | [InMemory] |
| 9 | 覆った割合（カバレッジ）は、試験の走らせ方に合う道具で取る | 数字が出ない | 無い | [カバレッジ]（WARN） |

決まり 2 と、決まり 4 の `Task.Delay` は、試験の属性の付いたメソッドの中だけを見るので、助けの関数の中の分岐は落としません。属性は `[Fact]`・`[Theory]`・`[Test]`・`[TestCase]`・`[TestCaseSource]`・`[TestMethod]`・`[DataTestMethod]` の 7 つです。
一方で決まり 5〜8 は、試験のファイルの全体を見ます。試験の属性を書いたファイルも、試験のファイルとして見ます。ただし `Thread.Sleep` を落とすのは、名前で見分けた試験のファイルだけです。

試験のファイルは 2 種類あります。1 つは、名前が `Tests`・`Test` か、`.Tests`・`.Test` で終わるディレクトリの下のファイルです。ディレクトリの名前は大文字と小文字を問わないので、`tests` も当たります。もう 1 つは、名前が `Test.cs`・`Tests.cs`・`Spec.cs` で終わるファイルで、こちらは大文字と小文字を区別します。UnitTests のように点の無い名前のディレクトリは、試験のディレクトリと見ません。

決まり 7 の検査が拾うのは、SQLite のメモリーの DB（`Data Source=:memory:`）で本物を置き換える書き方です。一方で `WebApplicationFactory` を使っているかどうかは、検査では分からないので人が見ます。

決まり 9 の [カバレッジ] の WARN は、試験のプロジェクトが coverlet.collector を参照し、Microsoft.Testing.Platform で走らせるときに出ます。Microsoft.Testing.Platform で走らせるとは、`UseMicrosoftTestingPlatformRunner` が true か、`global.json` にその名前があることです。

## 3. 試験のライブラリの注意

次の 4 つは足す前に確かめる物で、版は NuGet の一覧で 2026-12-07 に照合しました。検査はどのプロジェクトでも `.csproj` の版を読み、当てはまれば [部品] の WARN を出します。EF Core の InMemory だけは試験のプロジェクトに限り、[InMemory] の FAIL です。FluentAssertions と Moq の版は、`Directory.Packages.props` でまとめていると見えません。

| 物 | 起きたこと | 今の版 | 検査 |
|---|---|---|---|
| xUnit の v2（パッケージ xunit） | 非推奨になった。後継は xunit.v3 で、v2 が直すのは脆弱性だけ | 2.9.3 が最後 | [部品]（WARN） |
| FluentAssertions | 8 系からライセンスが非商用に限られ、商用は有料の契約が要る | 8.11.0 | [部品]（WARN） |
| Moq | 4.20.0 に、開発者の情報を外へ送る部品が入り、4.20.1 で外れた | 4.21.0 | [部品]（4.20.0 だけ WARN） |
| EF Core の InMemory | 試験のプロジェクトの参照は、決まり 8 の [InMemory] の FAIL | 11.0.0 | [InMemory] |

FluentAssertions の代わりには、7 系から分かれた AwesomeAssertions があります。どれに移すかは、依頼者がライセンスを読んで決めます。

## 4. 確かめていない物

次の 3 つは、照合が済んでいません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| coverlet.collector が Microsoft.Testing.Platform で数字を出さないこと | 資料を読んだだけで、手元で照合していない | 試験のプロジェクトで、2 つの走らせ方で割合を取って比べる |
| Moq と AwesomeAssertions の経緯 | 資料を読んだだけで、手元で照合していない | 各パッケージの公開の記録を読む |
| 一覧に無い属性の試験（独自の属性） | 属性の一覧は 7 つに限った | 誤って通った例を、評価に足す |

## 5. 出典

参照日はどれも 2026-12-07 です。

- xUnit の解析器の規則。https://xunit.net/xunit.analyzers/rules/
- NUnit の解析器の規則。https://github.com/nunit/nunit.analyzers/tree/master/documentation
- MSTest の解析器の規則。https://learn.microsoft.com/en-us/dotnet/core/testing/mstest-analyzers/mstest0003
- NuGet の版の一覧（xunit）。https://api.nuget.org/v3-flatcontainer/xunit/index.json
- NuGet の版の一覧（xunit.v3）。https://api.nuget.org/v3-flatcontainer/xunit.v3/index.json
- NuGet の版の一覧（FluentAssertions）。https://api.nuget.org/v3-flatcontainer/fluentassertions/index.json
- NuGet の版の一覧（Moq）。https://api.nuget.org/v3-flatcontainer/moq/index.json
- NuGet の版の一覧（EF Core の InMemory）。https://api.nuget.org/v3-flatcontainer/microsoft.entityframeworkcore.inmemory/index.json
- FluentAssertions のライセンスの文。https://github.com/fluentassertions/fluentassertions/blob/main/LICENSE
- EF Core の試験の文書。https://learn.microsoft.com/en-us/ef/core/testing/
