# EF Core の決まり

> **3 行でわかる要約**
> 1. EF Core（表とオブジェクトを結ぶ .NET の道具）の 15 の決まりです。C# のスキルを足す前の調査で選びました。
> 2. 検査の efcore-check は、既定で git diff の足した行を読みます。10 の決まりを FAIL で落とし、4 つは WARN で候補を出します。
> 3. 決まり 4 と、決まり 10 で同時実行トークンを付けたかは、人が確かめます。dotnet build は回さず、解析器の EF1002・EF1003 は依頼者の手元のビルドで見ます。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| DbContext | DB との 1 回のやり取りを受け持つ部品。読んだ行を覚えて（追跡して）、SaveChanges で書く |
| 追跡 | DbContext が、読んだ行の元の値と今の値を覚えておくこと。読むだけの一覧では外す（AsNoTracking） |
| 射影 | `Select` で、要る列だけを新しい型に詰めて読むこと。DB からは、その列だけが来る |
| マイグレーション | 表の形を変える手順のコード。`dotnet ef migrations add` が下書きを作り、Up で進め、Down で戻す |
| 遅延読み込み | 関連の欄に触れた時に、そのつど問い合わせを打つ仕組み。一覧では N+1（1 行ごとの問い合わせ）になる |
| 実行戦略 | 接続の失敗を再試行する仕組み。`EnableRetryOnFailure` で有効にする |
| 同時実行トークン | 行の版を表す列。読んだあとに他の人が直していたら、保存の時に例外になる |
| SQL インジェクション | 外から来た値が、SQL の一部として動く誤り |
| トランザクション | 複数の書き込みを、全部か無しかで DB に反映する単位。`BeginTransaction` で張り、`Commit` で確定する |
| 札 | 検査の出力で [ ] に入る、決まりの名前。[生の SQL] や [順序] のように書く |

## 2. 15 の決まり

決まりは 15 個で、「検査」の列はどの札で落とすかを示します。「解析器」の列は、同じ誤りを警告する規則の番号です。

| # | 決まり | 解析器 | 検査 |
|---|---|---|---|
| 1 | 生の SQL は `FromSql`・`ExecuteSql` で書き、名前が `Raw` で終わる命令に補間や連結の文字を渡さない | EF1002、EF1003 | [生の SQL] |
| 2 | 遅延読み込みの部品を足さず、関連は `Include` か射影で先に読む | なし | [遅延読み込み] |
| 3 | 集まりの `Include` を 2 本以上並べたら、問い合わせを分けるかどうかを明示する | なし | [分割]（WARN） |
| 4 | 読むだけの一覧は列を絞り、`AsNoTracking` と `Take` を付ける | なし | 人の確認 |
| 5 | 繰り返しの中で `SaveChanges` を呼ばない | なし | [繰り返しの保存]（WARN） |
| 6 | `ExecuteUpdate`・`ExecuteDelete` を、追跡した変更と混ぜない | なし | [一括の更新]（WARN） |
| 7 | `DbContext` は要求ごとに短く使い、長く持たない | なし | [DbContext の寿命] |
| 8 | 本番の DB のマイグレーションは、専用の実行ファイルか `--idempotent` のスクリプトで当てる。`EnsureCreated` を書かない | なし | [マイグレーションの適用] |
| 9 | マイグレーションのコードを読み、改名が「消して足す」になっていないかを確かめる | なし | [列の消失] |
| 10 | 同時に直される実体に同時実行トークンを付け、その例外を握りつぶさない | なし | [同時実行]。トークンは人の確認 |
| 11 | 再試行つきの接続で自分でトランザクションを張るときは、実行戦略の中に全部入れる | なし | [実行戦略] |
| 12 | `Skip`・`Take` には、一意に決まる `OrderBy` を付ける | なし | [順序]（WARN） |
| 13 | 絞る前に `ToList`・`AsEnumerable` を呼ばない | なし | [絞る前の読み込み] |
| 14 | 入出力は名前が `Async` で終わる命令で呼び、`CancellationToken` を渡す | CA2016、CA1849 | [非同期] |
| 15 | 接続文字列の秘密を設定のファイルに書かない。`EnableSensitiveDataLogging` は開発だけにする | なし | [秘密とログ] |

止める失敗は、決まりごとに違います。1 は SQL インジェクションで、9 は列のデータの消失です。2・5・13 は問い合わせの数かメモリの量を、件数に比例して増やします。7 は DbContext の状態を要求の間で混ぜ、他の利用者の行を返すことがあります。

3・5・6・12 を WARN にしたのは、行の形だけでは誤りと決められないからです。3 の Include が集まりか 1 件かは、型を見ないと分かりません。12 の並べる列が一意かは、表の制約を見ないと分かりません。検査は候補の行を出し、人が 1 件ずつ確かめます。

4 は人の確認だけです。どの一覧が読むだけかを、行の形からは決められません。査読で、射影・AsNoTracking・Take の 3 つが揃っているかを見ます。

## 3. 型

DbContext と読むだけの問い合わせの型は、雛形 `../templates/ef-core/` にあります。完成例は `../examples/ef-core/` で、説明は `../examples/ef-core/efcore-example.md` にあります。

| 部品 | 書き方 |
|---|---|
| 登録 | `AddDbContext<T>` の既定（Scoped）のまま。長く生きる部品から使うときは `IDbContextFactory<T>` で作る |
| 接続 | 接続文字列は `GetConnectionString` で設定から読む。`EnableRetryOnFailure` で再試行を付ける |
| 一覧 | `AsNoTracking`、`Where`、一意の列の `OrderBy`、`Take`、`Select` の射影、`ToListAsync(ct)` の順 |
| 関連 | `Include` で先に読む。集まりを 2 本以上読むなら `AsSplitQuery` を付けるか、`UseQuerySplittingBehavior` で既定を決める |
| 生の SQL | `FromSql($"… {値}")` と `ExecuteSql($"… {値}")`。値は SQL の引数になる |
| 書き込み | 変更を積んでから 1 回だけ `SaveChangesAsync(ct)`。版が合わない例外は捕まえて 409 に変える |
| 一括の更新 | `ExecuteUpdateAsync` は、追跡した変更とは別の処理に置く |
| トランザクション | `db.Database.CreateExecutionStrategy().ExecuteAsync(…)` の中で、BeginTransaction から Commit までを書く |
| マイグレーション | 下書きの Up を読み、改名は `RenameColumn` に直す。本番には `--idempotent` のスクリプトか、専用の実行ファイルで当てる |

## 4. 行の照合の決まり

efcore-check は、`skills/csharp/scripts/cs_common.py` の字句の部品で読みます。文字列とコメントの中身は空白に替えてから照合するので、その中の語では落ちません。問い合わせのラムダの中の呼び出し（`Where(o => o.Lines.Any())` の Any など）は、DB の側で動くので、[順序]・[絞る前の読み込み]・[非同期] では数えません。

| 札 | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [生の SQL] | FromSqlRaw・ExecuteSqlRaw・ExecuteSqlRawAsync・SqlQueryRaw の 1 つ目の引数の補間、`+` の連結、`string.Format`。前の文で組んだ変数も追う | 定数の SQL と `{0}` の引数、決まった文字列どうしの `+`、`FromSql($"…")` |
| [遅延読み込み] | `UseLazyLoadingProxies()`、`ILazyLoader`、`.csproj` の Proxies のパッケージ | `Include` と射影 |
| [分割] | Include が 2 本以上で、AsSplitQuery も AsSingleQuery も無い文（WARN） | どちらかを書いた文。ツリーのどこかで UseQuerySplittingBehavior を決めたとき |
| [繰り返しの保存] | foreach・for・while・do・ForEach の中の SaveChanges（WARN） | 繰り返しの外の 1 回の保存 |
| [一括の更新] | 同じ関数の中の ExecuteUpdate か ExecuteDelete と、SaveChanges（WARN） | 別の関数に分けた物 |
| [DbContext の寿命] | DbContext の子の `AddSingleton`、`ServiceLifetime.Singleton`、static の欄 | `AddDbContext` の既定と、`IDbContextFactory` |
| [マイグレーションの適用] | EnsureCreated（試験のプロジェクトは除く）。Web のプロジェクトの `Database.Migrate()` | 専用の実行ファイル（Web でないプロジェクト）の Migrate |
| [列の消失] | マイグレーションの Up の中の DropColumn・DropTable と、DROP COLUMN か DROP TABLE の SQL | Down の中の DropColumn、RenameColumn |
| [同時実行] | 空の `catch (DbUpdateConcurrencyException)`。SaveChanges を囲んだ空の `catch (DbUpdateException)` と `catch (Exception)`、型の無い空の catch | 例外を受けて結果を返す catch |
| [実行戦略] | ツリーに EnableRetryOnFailure があるのに、Execute か ExecuteAsync の外で張る BeginTransaction と TransactionScope | `db.Database.CreateExecutionStrategy().ExecuteAsync(…)` の中のトランザクション |
| [順序] | OrderBy の無い Skip・Take。最後の OrderBy か ThenBy の中に、名前が Id で終わる語が無い（どちらも WARN） | `OrderBy(o => o.Id)`、`ThenBy(o => o.Id)` で締めた並び |
| [絞る前の読み込み] | ToList・ToListAsync・ToArray・ToArrayAsync・AsEnumerable・AsAsyncEnumerable のあとに続く Where。同じ文の呼び出しの鎖だけを見る | Where を先に置いた問い合わせ |
| [非同期] | async の関数の中の、DB を読む同期の命令（ToList・SaveChanges ほか）。関数が受けた CancellationToken を、Async の命令に渡していない | `await db.SaveChangesAsync(ct)` |
| [秘密とログ] | 開発の条件の外の EnableSensitiveDataLogging。パスワード入りの接続文字列 | IsDevelopment の if の中か、`EnableSensitiveDataLogging(env.IsDevelopment())` |

Id で終わる名前は一意と見なすので、CustomerId で並べても WARN は出ません。並べる列が一意かは、査読で確かめます。

検査は、DbContext の子のクラスの名前と、EnableRetryOnFailure の有無を、ディレクトリの全部の `.cs` から拾います。DB を読む文かどうかは、DbContext の型の欄か引数の名前で見分けます。`db`・`context`・`_db` などのよくある名前も、DB と見なします。

決まり 13 は、1 つの文の中の呼び出しの鎖だけを見ます。ToList した変数を次の文で絞る書き方は拾えないので、査読で確かめます。

## 5. 許す注釈の形

許す注釈は `efcore-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。理由の無い `efcore-check-ok:` は効きません。

```csharp
// efcore-check-ok: 2026-11 に、使う処理が 0 件だと数えた古い表。写しは別の取り出しで残した
migrationBuilder.DropTable(name: "LegacyCoupons");
```

[生の SQL] の FAIL には、許す注釈がありません。組み立てた SQL は、`FromSql` の補間に書き直せば通ります。表の名前のように引数にできない部分は、決まった候補から定数を選ぶ形にします。ほかの決まりと WARN は、事情が 1 行で分かる理由を書けば通ります。

## 6. 範囲と道具

範囲は 2 つで、aspnet-check と同じです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

見るファイルは `.cs` と `.csproj` で、マイグレーションのファイルも含みます。`.cs` は、EF Core を読み込むファイルか、EF Core のパッケージを持つプロジェクトの物だけを見ます。試験のプロジェクトは、`Microsoft.NET.Test.Sdk` のパッケージか `IsTestProject` で見分けます。パスに `fixtures`・`bin`・`obj` を含むファイルは見ません。

外の道具は動かさないので、`dotnet build` と `dotnet format` も回しません。対象のツリーの MSBuild の設定が、コードを動かせるからです。回さない旨は、出力の INFO の 1 行で毎回知らせます。EF1002・EF1003・CA2016・CA1849 は、依頼者の手元のビルドで警告にします。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と、同じ形の `WARN` の行と、`INFO` の行です。最後に `RESULT: PASS|FAIL efcore-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の 1 行を出して終わります。

## 7. ほかの決まりとの境

同じ誤りを 2 つの検査が持たないよう、受け持ちを分けました。

| 物 | 受け持ち | efcore-check との関係 |
|---|---|---|
| 表の形・制約・インデックスと、移行の段 | `schema-and-sql.md` の schema-check と sql-check、`data-performance-ops.md` | efcore-check は C# のコードだけを見る。移行の段の表と、意味を変えない足し算の決まりは、あちらに従う |
| 問い合わせの数と p99 | `data-performance-ops.md` の query-count-check | efcore-check は N+1 を生む書き方の候補だけを出す。数は query-count-check で測る |
| appsettings の接続文字列 | `aspnet-core.md` の aspnet-check の [秘密] | efcore-check は `.cs` の中の接続文字列だけを見る |
| C# の言語の書き方 | csharp のスキル（`skills/csharp/`） | 見ない。EF Core の部品の呼び方だけを見る |

## 8. 確かめた物と、確かめていない物

決まりと解析器の番号は、C# のスキルを足す前の調査の記録から写しました。この段を作るときに、公開の文書を開き直してはいません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 完成例と雛形がビルドできるか | この機械に `dotnet` が無い | 依頼者の手元で `dotnet build` を回す |
| EF Core 10 の `ExecuteUpdateAsync` が、完成例のラムダの形を受けるか | 版ごとの引数の型の変化を読んでいない | 完成例を EF Core 10 でビルドする |
| 未出荷の EF1004 が見る誤り | 調査の記録に「別の誤りを見る」とあるだけ | 出典の EF Core の解析器の出荷の表を読む |
| パッケージの版（完成例の 10.0.0） | NuGet の一覧を開いていない | 依頼者の環境の .NET の版にそろえる |

## 9. 出典

元にした調査は、依頼者の手元の記録です。この段に効く出典を、その記録から引きました。参照日はどれも 2026-12-07 で、照合済みか読んだだけかは、その記録のままです。

- EF Core の文書（生の SQL、問い合わせ、マイグレーション、同時実行、接続の回復、試験。読んだだけ）。https://learn.microsoft.com/en-us/ef/core/querying/sql-queries
- EF Core の解析器の出荷の表（照合済み）。https://github.com/dotnet/efcore/blob/main/src/EFCore.Analyzers/AnalyzerReleases.Shipped.md
- 解析の概要と CA の規則のページ（照合済み）。https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/overview
- NuGet の版の一覧（照合済み）。https://api.nuget.org/v3-flatcontainer/microsoft.entityframeworkcore/index.json
