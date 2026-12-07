# ASP.NET Core の決まり

> **3 行でわかる要約**
> 1. ASP.NET Core（.NET の Web のフレームワーク）の 18 の決まりです。C# のスキルを足す前の調査で選びました。
> 2. 検査の aspnet-check は、既定で git diff の足した行を読み、16 の決まりを拾います。決まり 12 と 18 は WARN で、決まり 15 の再試行と 17 の個人情報も WARN です。
> 3. 決まり 2 と 4、決まり 13 のうち部品の寿命は、人が確かめます。dotnet build は回さず、解析器の規則は依頼者の手元のビルドで見ます。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| ミドルウェア | 要求を順に通す部品。`app.UseRouting()` のように、起動のファイルで並べる |
| 起動のファイル | `WebApplication.CreateBuilder` を書いたファイル。ふつうは Program.cs |
| エンドポイント | 1 つの URL と HTTP の動詞を受け持つ処理。Minimal API では `MapGet` などで足す |
| Minimal API | コントローラーを使わず、経路と処理を並べて書く API の書き方 |
| FallbackPolicy | 認可の属性が無いエンドポイントに掛かる、既定の認可の方針 |
| 画面のアプリ | `AddRazorPages`・`AddControllersWithViews`・`AddRazorComponents`・`AddMvc` のどれかを呼ぶアプリ。決まり 9 だけが、このアプリに掛かる |
| 部品の登録 | `builder.Services` に部品（サービス）を足すこと。寿命は Singleton・Scoped・Transient の 3 つ |
| 解析器 | ビルドのときにコードを読み、誤りを警告する道具。ASP.NET Core の規則は ASP0000 のような番号 |
| CSRF | 利用者のブラウザーに、意図しない要求を送らせる攻撃。ASP.NET Core は Antiforgery の部品で守る |
| CORS | 別の origin（スキーム・ホスト・ポートの組）のページから、ブラウザーが API を呼ぶための許可 |
| 札 | 検査の出力で [ ] に入る、決まりの名前。[既定の認可] や [公開の口] のように書く |

## 2. 18 の決まり

決まりは 18 個で、「検査」の列はどの札で落とすかを示します。「解析器」の列は、同じ誤りを警告する規則の番号です。

| # | 決まり | 解析器 | 検査 |
|---|---|---|---|
| 1 | 既定を要認証にする（FallbackPolicy）。公開のエンドポイントだけ `AllowAnonymous` にし、理由を付ける | なし | [既定の認可] |
| 2 | 資源ごとの認可は、資源を読んだあとに `AuthorizeAsync` で確かめる | なし | 人の確認 |
| 3 | `UseAuthorization` は `UseRouting` のあとに置き、`UseCors` はその間に置く | ASP0001 | [順] |
| 4 | 入力は専用の型で受け、DB の実体に束縛しない | なし | 人の確認 |
| 5 | コントローラーに `[ApiController]` を付ける。Minimal API は `AddValidation()` を呼ぶ | ASP0033〜ASP0038 | [検証] |
| 6 | `AddProblemDetails` と `UseExceptionHandler` を呼ぶ。開発者向けの例外ページを条件なしで出さない | なし | [例外] |
| 7 | `AllowAnyOrigin` と `AllowCredentials` を組まない | なし | [CORS] |
| 8 | フォームを受けるエンドポイントで、CSRF の守りを外さない | なし | [CSRF] |
| 9 | 画面のアプリは `UseHttpsRedirection` と、本番だけの `UseHsts` を呼ぶ | なし | [HTTPS] |
| 10 | `KnownProxies` と `KnownIPNetworks` を空にしない | なし | [プロキシ] |
| 11 | `appsettings*.json` とコードに秘密を書かない | なし | [秘密] |
| 12 | 設定は型に束ね、`ValidateOnStart` を付ける | なし | [設定の検証]（WARN） |
| 13 | `BuildServiceProvider` を呼ばない。長く生きる部品から、要求ごとの部品を直に引かない | ASP0000 | [部品の寿命]。寿命は人の確認 |
| 14 | 裏の仕事（`BackgroundService`）の例外を、無視する設定にしない | なし | [裏の仕事] |
| 15 | `HttpClient` は `IHttpClientFactory` で作り、再試行の設定を付ける | なし | [HttpClient]（再試行は WARN） |
| 16 | 要求の大きさの上限を外さない。レート制限の拒否は 429 で返す | なし | [上限] |
| 17 | ログの文は定数にし、補間と連結を渡さない。個人情報を出さない | CA2254 | [ログ]（個人情報は WARN） |
| 18 | `MapOpenApi` は開発環境だけにする。`MapHealthChecks` に認可かホストの絞りを付ける | なし | [公開の口]（WARN） |

止める失敗は、決まりごとに違います。1 と 2 は他人の資源を読める誤りで、3 は認可と CORS が効かない誤りです。7 と 8 は他のサイトからの要求を通し、11 は秘密をリポジトリに残します。13 は部品を二重に作り、要求をまたいで状態を混ぜます。

決まり 2 と 4 を人が見るのは、資源と入力の型を行の形から決められないからです。資源を読んだあとで `AuthorizeAsync` の判定があるか、査読で確かめます。入力の型が DB の実体と同じクラスでないかも、同じ時に見ます。

決まり 5 の `AddValidation()` は .NET 10 から入った部品です。`.csproj` の TargetFramework が net9.0 以前なら、検査はこの点を問いません。決まり 16 の 429 は、レート制限の部品の既定が 503 だから足した決まりです。

## 3. 型

Minimal API の小さなアプリの型は、雛形 `../templates/aspnet-core/Program.cs` にあります。完成例は `../examples/aspnet-core/` で、説明は `../examples/aspnet-core/aspnet-example.md` にあります。

| 部品 | 書き方 |
|---|---|
| 認可 | `AddAuthorizationBuilder().SetFallbackPolicy(…)` で既定を要認証にする。資源の判定は `AuthorizationHandler<要件, 資源>` の 1 か所に集める |
| 入力と応答 | 入力は record で受け、検証の属性を付ける。応答も別の record にし、原価や持ち主の欄を返さない |
| 設定 | `AddOptions<T>().BindConfiguration(…).ValidateDataAnnotations().ValidateOnStart()` で束ねる |
| CORS | 許す origin を設定から読み、`WithOrigins` に並べる。動詞と見出しも、使う物だけを並べる |
| ミドルウェアの順 | `UseForwardedHeaders`、`UseExceptionHandler`、`UseRouting`、`UseCors`、`UseAuthentication`、`UseAuthorization`、`UseRateLimiter` の順 |
| 外の API | `AddHttpClient<型>()` に `AddStandardResilienceHandler()` を付け、型つきの呼び手で使う |
| 公開のエンドポイント | 契約の文書は開発の環境だけで出す。ヘルスチェックのエンドポイント（MapHealthChecks）は、管理のネットワークのポートに絞る |

## 4. 行の照合の決まり

aspnet-check は、`skills/csharp/scripts/cs_common.py` の字句の部品で読みます。文字列とコメントの中身は空白に替えてから照合するので、その中の語では落ちません。

| 札 | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [既定の認可] | 理由の無い `[AllowAnonymous]` と `.AllowAnonymous()`。どこにも FallbackPolicy が無い起動のファイル | 理由の注釈つきの AllowAnonymous。拡張メソッドの中の SetFallbackPolicy |
| [順] | 起動のファイルの全体で、決まり 3 の順を違えた並び。UseAuthorization が UseRouting の前、UseCors が UseRouting の前か UseAuthorization のあと、UseAuthentication が UseAuthorization のあとの 4 通り | UseRouting を書かない並び（暗に先頭に入る） |
| [検証] | `[ApiController]` の無い ControllerBase の子。AddValidation の無い Minimal API | クラスか assembly に付けた ApiController |
| [例外] | 開発の条件の外の `UseDeveloperExceptionPage`。AddProblemDetails か UseExceptionHandler の欠け | `if (app.Environment.IsDevelopment())` の中の例外ページ |
| [CORS] | 1 つの文の中の `AllowAnyOrigin` か `SetIsOriginAllowed(_ => true)` と、`AllowCredentials` | `WithOrigins(…)` と `AllowCredentials` |
| [CSRF] | `[IgnoreAntiforgeryToken]`、`.DisableAntiforgery()` | 理由の注釈つきの物（署名で守る webhook のエンドポイントなど） |
| [HTTPS] | 画面のアプリで、UseHttpsRedirection か UseHsts が無い。開発の外の条件に入っていない UseHsts | `if (!app.Environment.IsDevelopment())` の中か、開発の if の else の中の UseHsts |
| [プロキシ] | `KnownProxies.Clear()`、`KnownIPNetworks.Clear()`、`KnownNetworks.Clear()` | `KnownProxies.Add(…)` |
| [秘密] | 秘密らしい名前への文字の代入。パスワード入りの接続文字列。`SymmetricSecurityKey` に渡す文字。appsettings の秘密らしい鍵の値 | 空の値、`<user-secrets>` のような置き場の印、名前の末尾が Name・Url・Issuer などの鍵 |
| [設定の検証] | 設定から束ねるのに ValidateOnStart の無い文。`GetSection(…).Get<T>()` | 設定から読まない `Configure<T>(o => …)` |
| [部品の寿命] | `BuildServiceProvider()` | 部品を引数で受ける書き方 |
| [裏の仕事] | `BackgroundServiceExceptionBehavior.Ignore` | 既定の StopHost |
| [HttpClient] | `new HttpClient()`（FAIL）。再試行の無い AddHttpClient と、ConfigureHttpClientDefaults と二重の再試行（WARN） | 型つきの呼び手と `AddStandardResilienceHandler()` |
| [上限] | `[DisableRequestSizeLimit]`、`MaxRequestBodySize = null` か MaxValue、429 でない RejectionStatusCode、RejectionStatusCode の無い AddRateLimiter | `RejectionStatusCode = StatusCodes.Status429TooManyRequests` |
| [ログ] | ログの文の補間、`+` の連結、`string.Format`（FAIL）。{Email} のような個人情報らしい名前の穴（WARN） | `LogInformation("Order {OrderId} saved", id)` |
| [公開の口] | 開発の条件の外の MapOpenApi と UseSwagger。RequireAuthorization も RequireHost も無い MapHealthChecks | 開発の if の中の MapOpenApi、RequireHost を付けた MapHealthChecks |

起動のファイルが差分に入ったときは、順と設定の欠けをファイルの全体で見ます。順の誤りは足した行の外にあっても効くので、こうしています。ほかの札は、差分の行だけを見ます。呼ぶべき設定の欠けは、ディレクトリの全部の `.cs` から探します。FallbackPolicy を拡張メソッドに分けて書いても、欠けとは見ません。

開発の環境の条件は、囲む if の文から読みます。`IsDevelopment()` の if の中は開発だけ、その else と否定の if の中は開発の外と見ます。`IsProduction()` の if の中も、開発の外と見ます。

## 5. 許す注釈の形

許す注釈は `aspnet-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。理由の無い `aspnet-check-ok:` は効きません。起動のファイルで設定が欠けているという FAIL は、`WebApplication.CreateBuilder` の戻りの変数の `Build()` の行（ふつうは `builder.Build()`）に出ます。その行の 1 つの注釈で、[既定の認可]・[検証]・[例外]・[HTTPS] の欠けがまとめて通ります。

```csharp
// aspnet-check-ok: ヘルスチェックは認証の前に呼ばれる。管理のネットワークのポートだけに絞る
app.MapHealthChecks("/healthz").RequireHost("*:8081").AllowAnonymous();
```

[CORS] の FAIL には、許す注釈がありません。`AllowAnyOrigin` との組は、ASP.NET Core が実行の時に断ります。`SetIsOriginAllowed(_ => true)` との組は動きますが、どのサイトの要求にも資格つきで答えます。代わりに許す origin を並べれば、この札は消えます。ほかの決まりと WARN は、事情が 1 行で分かる理由を書けば通ります。

## 6. 範囲と道具

範囲は 2 つで、FastAPI と Django の検査 pyweb-check と同じです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

見るファイルは `.cs` と `appsettings*.json` と `.csproj` です。`.cs` は、近くの `.csproj` の Sdk が `Microsoft.NET.Sdk.Web` のときだけ見ます。`.csproj` が見つからないときは、ASP.NET Core を読み込むファイルだけを見ます。パスに `fixtures`・`bin`・`obj` を含むファイルは見ません。

外の道具は動かさないので、`dotnet build` と `dotnet format` も回しません。対象のツリーの MSBuild（.NET のビルドの道具）の設定が、コードを動かせるからです。回さない旨は、出力の INFO の 1 行で毎回知らせます。解析器の規則（ASP0000 ほか）は、依頼者の手元のビルドで警告にします。警告に上げる設定は、`skills/csharp/templates/Directory.Build.props` を開いて写します。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と同じ形の `WARN`、それに `INFO` の行で、最後に `RESULT: PASS|FAIL aspnet-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の 1 行を出して終わります。

## 7. ほかの決まりとの境

同じ誤りを 2 つの検査が持たないよう、受け持ちを分けました。

| 物 | 受け持ち | aspnet-check との関係 |
|---|---|---|
| C# の言語の書き方（null、async、例外、型） | csharp のスキル（`skills/csharp/`） | 見ない。ASP.NET Core の部品の呼び方だけを見る |
| 契約の CORS（`x-cors`）と応答の形 | `contract-and-errors.md` の contract-check | 契約は JSON を、aspnet-check は実装を見る。両方を合わせる |
| Cookie・守りのヘッダー・外の URL の取得 | `skills/security/references/web-hardening.md` の web-hardening-check | aspnet-check は 18 の決まりだけを見る |
| DbContext と問い合わせ | `ef-core.md` の efcore-check | aspnet-check は見ない |
| 秘密の置き場と入れ替え | infra のスキル | aspnet-check は、コードと appsettings の直書きだけを見る |

## 8. 確かめた物と、確かめていない物

決まりと解析器の番号は、C# のスキルを足す前の調査の記録から写しました。この段を作るときに、公開の文書を開き直してはいません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 完成例と雛形がビルドできるか | この機械に `dotnet` が無い | 依頼者の手元で `dotnet build` を回す |
| 解析器の ASP0033〜ASP0038 の中身と、ASP0026 が決まり 1 の欠けを見るか | 調査の記録の表から写しただけ。ASP0026 は、AllowAnonymous が Authorize を上書きするのを見る規則の疑いがあるので、決まり 1 の欄は「なし」にした | 出典の ASP.NET Core の解析器の一覧を読む |
| `AddValidation()` が record の引数の属性を見るか | .NET 10 の文書を読んでいない | 完成例の OrderCreate に空の Lines を送る |
| .NET 11 の自動の CSRF の守りの範囲 | 調査の記録で、文書の 2 か所が揃わないとされた | 出典の CSRF の文書の 2 か所を読み比べる |
| `AllowAnyOrigin` と `AllowCredentials` の組を、実行の時に断ること | 手元の知識で書き、文書を開き直していない | 出典の CORS の文書を読む |
| レート制限の既定の拒否が 503 であること | 手元の知識で書き、文書を開き直していない | 出典の ASP.NET Core の文書のレート制限の節を読む |
| パッケージの版（完成例の 10.0.0） | NuGet の一覧を開いていない | 依頼者の環境の .NET の版にそろえる |

## 9. 出典

元にした調査は、依頼者の手元の記録です。この段に効く出典を、その記録から引きました。参照日はどれも 2026-12-07 で、照合済みか読んだだけかは、その記録のままです。

- ASP.NET Core の解析器の一覧（照合済み）。https://learn.microsoft.com/en-us/aspnet/core/diagnostics/code-analysis
- 解析の概要と CA の規則のページ（照合済み）。https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/overview
- ASP.NET Core の文書（認可、CORS、HTTPS、プロキシ、秘密、設定、エラー。読んだだけ）。https://learn.microsoft.com/en-us/aspnet/core/security/authorization/policies
- ASP.NET Core best practices（読んだだけ）。https://learn.microsoft.com/en-us/aspnet/core/fundamentals/best-practices
- ASP.NET Core の CSRF の守りの文書（照合済み）。https://learn.microsoft.com/en-us/aspnet/core/security/anti-request-forgery
- OWASP の .NET Security Cheat Sheet（読んだだけ）。https://cheatsheetseries.owasp.org/cheatsheets/DotNet_Security_Cheat_Sheet.html
- プロジェクトの SDK の文書（照合済み）。https://learn.microsoft.com/en-us/dotnet/core/project-sdk/overview
