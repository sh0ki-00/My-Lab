# 完成例: 注文の読み書きと改名のマイグレーションを EF Core で書く

> **3 行でわかる要約**
> 1. 注文を読み書きする層の完成例で、15 の決まりのうち 14 を守りました。残る決まり 8（マイグレーションの当て方）は、当てる側の手順で守ります。
> 2. 一覧は DB の側で絞って並べ、上限と射影を付けます。書き込みは 1 回だけ保存し、版の衝突を結果に変えます。
> 3. この置き場は efcore-check の `--all` で FAIL 0・WARN 0 です。この機械に dotnet が無いので、ビルドも DB への適用もしていません。

## 1. ファイルと決まりの対応

完成例には、DbContext・読むだけの問い合わせ・書き込み・マイグレーションを 1 組ずつ並べました。`.csproj` と 6 つの `.cs` のファイルで、どれがどの決まりの見本かを表にしました。決まりの番号は `../../references/ef-core.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `Shop.Data.csproj` | プロバイダーと設計の道具だけを持つ。遅延読み込みのパッケージは足さない | 2 |
| `ShopDbContext.cs` | 表の対応。注文の行に同時実行トークン（RowVersion）を付けた | 10 |
| `DataSetup.cs` | 登録。既定の Scoped、再試行つきの接続、分割の既定、開発だけの値のログ | 3・7・11・15 |
| `Orders/Order.cs` | 実体と、一覧の 1 行の record | 4 |
| `Orders/OrderQueries.cs` | 読むだけの問い合わせ。keyset（前のページの最後の Id より後ろを読む）の一覧、Include、FromSql の補間 | 1・2・4・12・13・14 |
| `Orders/OrderCommands.cs` | 書き込み。版の衝突、まとめての保存、一括の更新、実行戦略の中のトランザクション | 5・6・10・11・14 |
| `Migrations/20261207093000_RenameCustomerName.cs` | 改名のマイグレーション。下書きの「消して足す」を RenameColumn に直した | 9 |

1 ページの件数（50）と表の名前は、どれも架空です。決まり 8 は、マイグレーションを当てる側の話なので、完成例には実行ファイルを置いていません。本番では、`dotnet ef migrations script --idempotent` で作った SQL を、権限を絞った利用者で流します。破った書き方は、負例の置き場 `../../evals/fixtures/ef-core/bad/` にあります。

## 2. 直す前と直したあと

直す前の一覧は、全件を読み込んでからメモリの中で絞っていました。SKU で探す処理は、値の連結で組んだ SQL を、そのまま FromSqlRaw に渡していました。改名のマイグレーションも、dotnet ef が作った下書きのまま「消して足す」でした。

```csharp
// 直す前: 全件を読み、連結した SQL を流し、改名で列のデータを消す
public sealed class OrderQueries(ShopDbContext db)
{
    public async Task<List<Order>> ListAsync(long customerId, int page, CancellationToken ct)
    {
        var all = await db.Orders.ToListAsync(ct);
        return all.Where(o => o.CustomerId == customerId).Skip(page * 50).Take(50).ToList();
    }

    public IQueryable<Order> FindBySku(string sku) =>
        db.Orders.FromSqlRaw("SELECT o.* FROM Orders o JOIN OrderLines l ON l.OrderId = o.Id WHERE l.Sku = '" + sku + "'");

    public List<Order> Paid() => db.Orders.AsEnumerable().Where(o => o.Status == "paid").ToList();
}

// Migrations/20261207093000_RenameCustomerName.cs の Up
migrationBuilder.DropColumn(name: "Name", table: "Customers");
migrationBuilder.AddColumn<string>(name: "FullName", table: "Customers", maxLength: 100, nullable: true);
```

直す前のコードは、efcore-check の 3 件の FAIL で落ちます。札は [生の SQL]・[絞る前の読み込み]・[列の消失] の 3 種類です。ListAsync の誤りは 2 つの文に分かれているので、検査では拾えません。ToList した変数をあとで絞っていないかは、査読で見ます。

直したあとの一覧は `Orders/OrderQueries.cs` の ListAsync です。Where・OrderBy・Take・Select を DB の側で済ませ、最後に `ToListAsync(ct)` で読みます。SKU で探す処理は `FromSql` の補間にしたので、値は SQL の引数になります。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。回したのは 2026-12-07 です。

```text
$ bash skills/backend/scripts/efcore-check.sh --all skills/backend/examples/ef-core
INFO [道具] dotnet build と dotnet format は回さない（対象のツリーの MSBuild の設定がコードを動かせるため）。解析器の規則（EF1002・EF1003 ほか）は、依頼者の手元のビルドで見る
INFO [人の確認] 決まり 4（読むだけの一覧の列・AsNoTracking・Take）と、決まり 10 の同時実行トークンを付けたかは、検査では見ない。WARN の候補（3・5・6・12）は、人が 1 件ずつ確かめる
RESULT: PASS efcore-check (FAIL 0、WARN 0、見た行 223、ファイル 7、範囲 全体)
```

検査が見たのは、行の形と `.csproj` の中身だけです。この機械に dotnet が無いので、型の誤りが無いことは確かめていません。問い合わせが 1 回で済むことも、本物の DB では数えていません。数と p99 は、`../../references/data-performance-ops.md` の手順で query-count-check を回して確かめます。
