# 完成例: 注文の受付を、型と設定で誤りを止めて書く

> **3 行でわかる要約**
> 1. C# の決まりを守って書いた完成例で、注文の状態を読み、合計の金額と表示の名前を返します。
> 2. 時刻は TimeProvider から取り、SQL は引数で渡し、命令の引数は ArgumentList に 1 つずつ足します。
> 3. この置き場は `csharp-check.sh --all` で FAIL 0・WARN 0 ですが、dotnet が無い環境なので、ビルドは回していません。

## 1. ファイルと決まりの対応

完成例は、設定の 3 つと 2 つのプロジェクトです。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../references/cs-rules.md` の 2 節と 3 節、試験の番号は `../references/cs-tests.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `Directory.Build.props` | 推す設定の全文。雛形と同じ | 1 |
| `.editorconfig` | 解析器の規則を警告に上げる。雛形と同じ | 15〜18、T6 |
| `global.json` | 使う SDK の版の固定。雛形と同じ | 無い（`cs-rules.md` の 4 節の設定） |
| `src/Orders/Orders.csproj` | 注文のライブラリのプロジェクト。net10.0 | 無い（設定は Directory.Build.props から読む） |
| `src/Orders/Order.cs` | 注文と明細の record、状態の enum、網羅した switch 式 | 18、T1、T2、T4、T6 |
| `src/Orders/OrderStore.cs` | 注文の状態を、引数つきの SQL で読む | 11、15、16 |
| `src/Orders/OrderService.cs` | 時刻、外の API、命令の引数、例外の投げ直し | 4、5、6、7、10、16 |
| `tests/Orders.Tests/Orders.Tests.csproj` | 試験のプロジェクト。xunit.v3 を使う | 試験のライブラリの注意 |
| `tests/Orders.Tests/OrderTests.cs` | Fact と Theory の試験。分岐も待ちも無い | 試験の 1、2、4 |

`.editorconfig` は、名前が点で始まるので一覧に出にくいのですが、置き場の直下にあります。金額と日付は架空です。

## 2. 直す前と直したあと

直す前のコードは `async void` で、Task を `.Result` で待ち、時刻を `DateTime.Now` で取っていました。直したあとは、Task を返して await で待ち、時刻は渡された TimeProvider から取ります。

```csharp
// 直す前: 例外が呼び出し元へ戻らず、スレッドを止めて待ち、試験で時刻を止められない
public async void Describe(long id)
{
    var status = store.FindStatusAsync(id).Result;
    var now = DateTime.Now;
    Console.WriteLine($"{id}:{status}:{now}");
}
```

直したあとの本体は、`src/Orders/OrderService.cs` の `DescribeAsync` にあります。この関数は、取り消しの合図（CancellationToken）を先へ渡します。文字列は InvariantCulture で組みます。
直す前のコードを csharp-check に掛けた結果は、FAIL 2 件と WARN 1 件です。FAIL は [async-void] と [同期の待ち]、WARN は [時刻] です。

## 3. 検査の結果

完成例の置き場の全体を見た出力は、次のとおりです。2026-12-07 にこのリポジトリで回したもので、dotnet の無い環境でした。

```text
$ bash skills/csharp/scripts/csharp-check.sh --all skills/csharp/examples
INFO [道具] dotnet build と dotnet format は回さない。対象のツリーの MSBuild の設定がコードを動かせるため（手元で回すのは人が決める）
RESULT: PASS csharp-check (FAIL 0、WARN 0、見た行 151、ファイル 4、範囲 全体)
```

コンパイルが通るかと、解析器の警告が無いかは、dotnet build を回すまで確かめられていません。確かめたのは 2 つで、検査の決まりに当たる書き方が無い点と、雛形の 3 つが完成例と同じ中身である点です。どちらも `../evals/run.sh` が毎回確かめます。
