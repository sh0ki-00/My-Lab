using Microsoft.EntityFrameworkCore;

namespace Shop.Data.Orders;

public enum SaveOutcome
{
    Saved,
    NotFound,
    Conflict,
}

/// <summary>書き込み。変更は積んでから 1 回だけ保存する。</summary>
public sealed class OrderCommands(ShopDbContext db)
{
    /// <summary>状態を変える。版が合わなければ Conflict を返し、呼び手が 409 にする（決まり 10）。</summary>
    public async Task<SaveOutcome> ChangeStatusAsync(long id, string status, byte[] version, CancellationToken ct)
    {
        var order = await db.Orders.SingleOrDefaultAsync(o => o.Id == id, ct);
        if (order is null)
        {
            return SaveOutcome.NotFound;
        }

        db.Entry(order).Property(o => o.Version).OriginalValue = version;
        order.Status = status;
        try
        {
            await db.SaveChangesAsync(ct);
            return SaveOutcome.Saved;
        }
        catch (DbUpdateConcurrencyException)
        {
            return SaveOutcome.Conflict;
        }
    }

    /// <summary>まとめて足す。繰り返しの中では Add だけを呼び、保存は最後の 1 回（決まり 5）。</summary>
    public async Task AddLinesAsync(long orderId, IReadOnlyList<(string Sku, int Quantity)> lines, CancellationToken ct)
    {
        foreach (var (sku, quantity) in lines)
        {
            db.OrderLines.Add(new OrderLine { OrderId = orderId, Sku = sku, Quantity = quantity });
        }

        await db.SaveChangesAsync(ct);
    }

    /// <summary>古い注文を一括で閉じる。追跡した変更と混ぜない（決まり 6）。</summary>
    public Task<int> CloseStaleAsync(DateTimeOffset before, CancellationToken ct) =>
        db.Orders
            .Where(o => o.Status == "received" && o.CreatedAt < before)
            .ExecuteUpdateAsync(s => s.SetProperty(o => o.Status, "closed"), ct);

    /// <summary>2 つの表を 1 つのトランザクションで書く。再試行の接続なので、実行戦略の中に全部入れる（決まり 11）。</summary>
    public Task MoveLinesAsync(long fromId, long toId, CancellationToken ct) =>
        db.Database.CreateExecutionStrategy().ExecuteAsync(async () =>
        {
            await using var transaction = await db.Database.BeginTransactionAsync(ct);
            await db.OrderLines
                .Where(l => l.OrderId == fromId)
                .ExecuteUpdateAsync(s => s.SetProperty(l => l.OrderId, toId), ct);
            await db.Orders
                .Where(o => o.Id == fromId)
                .ExecuteUpdateAsync(s => s.SetProperty(o => o.Status, "merged"), ct);
            await transaction.CommitAsync(ct);
        });
}
