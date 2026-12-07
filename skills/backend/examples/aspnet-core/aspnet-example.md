# 完成例: 注文の API を ASP.NET Core の Minimal API で書く

> **3 行でわかる要約**
> 1. 注文の API の完成例で、18 の決まりのうち 15 を守りました。フォームと画面と裏の仕事の決まり 3 つ（8・9・14）は、この API に当たりません。
> 2. 既定は要認証で、資源を読んだあとに、持ち主かどうかを確かめます。設定は型に束ねて起動の時に検証し、CORS は許す origin を並べます。
> 3. この置き場は aspnet-check の `--all` で FAIL 0・WARN 0 です。この機械に dotnet が無いので、ビルドも起動もしていません。

## 1. ファイルと決まりの対応

完成例は Minimal API で書き、エンドポイントは注文を 1 件読む物と作る物の 2 つです。`.csproj` と `appsettings.json` と 7 つの `.cs` のファイルで、どれがどの決まりの見本かを表にしました。決まりの番号は `../../references/aspnet-core.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `Shop.Api.csproj` | Sdk が Web のプロジェクト。nullable と解析器の警告を有効にした | 13・17 の解析器 |
| `appsettings.json` | 秘密を書かない設定。認証の発行元と、許す origin を並べる | 11 |
| `ShopOptions.cs` | 設定の型。検証の属性を付けた | 12 |
| `Program.cs` | 起動のファイル。認可・検証・エラー・CORS・プロキシ・再試行・レート制限・ミドルウェアの順 | 1・3・5・6・7・10・12・15・16・18 |
| `Orders/OrderEndpoints.cs` | 注文のエンドポイント。読んだ注文の持ち主を確かめ、他人の注文は 404 で隠す | 2・17 |
| `Orders/OrderContracts.cs` | 入力と応答の record と、保存する Order。入力は Order に束縛しない | 4 |
| `Orders/OrderPolicies.cs` | 持ち主の判定。判定はこの 1 か所に集めた | 2 |
| `Orders/OrderStore.cs` | 完成例のための、メモリの中の置き場 | なし |
| `Rates/RateClient.cs` | 為替の API の型つきの呼び手。HttpClient は IHttpClientFactory が渡す | 15 |

単価・上限の数・プロキシの IP・ホストの名前は、どれも架空です。フォームと画面と裏の仕事の決まり 3 つ（8・9・14）は、どれも持たないので、この完成例には出てきません。破った書き方は、負例の置き場 `../../evals/fixtures/aspnet-core/bad/` にあります。

## 2. 直す前と直したあと

直す前の起動のファイルは、どの origin にも資格つきで答え、ミドルウェアの順を違えていました。開発者向けの例外ページも条件なしで出し、ログの文に利用者のメールを補間していました。

```csharp
// 直す前: 既定で誰でも呼べ、認可と CORS が効かず、例外とメールが外へ出る
var builder = WebApplication.CreateBuilder(args);
builder.Services.AddAuthorization();
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p.AllowAnyOrigin().AllowCredentials()));
var app = builder.Build();
app.UseDeveloperExceptionPage();
app.UseAuthorization();
app.UseRouting();
app.UseCors();
app.MapPost("/v1/orders", (Order order, ILogger<Program> log) =>
{
    log.LogInformation($"order {order.Id} from {order.Email}");
    return order;
});
app.Run();
```

直す前のコードは、aspnet-check の 9 件の FAIL で落ちます。札は [既定の認可]・[順]・[検証]・[例外]・[CORS]・[ログ] の 6 種類です。入力を Order で受けているのは決まり 4 の誤りですが、検査では拾えないので、査読で見ます。

直したあとの起動のファイルは `Program.cs` にあります。既定の認可は SetFallbackPolicy で要認証にしました。開けたのは、理由を付けたヘルスチェックのエンドポイント（MapHealthChecks）だけです。入力は OrderCreate で受け、応答は OrderOut にしたので、原価と持ち主の欄は外に出ません。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。回したのは 2026-12-07 です。

```text
$ bash skills/backend/scripts/aspnet-check.sh --all skills/backend/examples/aspnet-core
INFO [道具] dotnet build と dotnet format は回さない（対象のツリーの MSBuild の設定がコードを動かせるため）。解析器の規則（ASP0000 ほか）は、依頼者の手元のビルドで見る
INFO [人の確認] 決まり 2（資源ごとの認可）と 4（入力の型）、決まり 13 の部品の寿命は、検査では見ない
RESULT: PASS aspnet-check (FAIL 0、WARN 0、見た行 292、ファイル 9、範囲 全体)
```

検査が見たのは、行の形と設定の中身だけです。この機械に dotnet が無いので、型の誤りが無いことは確かめていません。パッケージの版（10.0.0）も、NuGet の一覧で確かめていません。依頼者の手元で `dotnet build` を回し、解析器の警告が 0 件かを確かめてから使います。
