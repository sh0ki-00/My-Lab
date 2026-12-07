using Microsoft.EntityFrameworkCore;

namespace Shop.Data.Orders;

/// <summary>読むだけの問い合わせ。</summary>
public sealed class OrderQueries(ShopDbContext db)
{
    public const int PageSize = 50;

    /// <summary>利用者の注文を、Id の keyset で 1 ページ読む。DB の側で絞り、列を射影し、上限を付ける。</summary>
    public Task<List<OrderRow>> ListAsync(long customerId, long afterId, CancellationToken ct) =>
        db.Orders
            .AsNoTracking()
            .Where(o => o.CustomerId == customerId && o.Id > afterId)
            .OrderBy(o => o.Id)
            .Take(PageSize)
            .Select(o => new OrderRow(o.Id, o.Status, o.TotalYen, o.Lines.Count))
            .ToListAsync(ct);

    /// <summary>1 件を行つきで読む。関連は Include で先に読む（決まり 2）。</summary>
    public Task<Order?> FindWithLinesAsync(long id, CancellationToken ct) =>
        db.Orders
            .AsNoTracking()
            .Include(o => o.Lines)
            .SingleOrDefaultAsync(o => o.Id == id, ct);

    /// <summary>生の SQL は FromSql に補間で渡す。値は SQL の引数になる（決まり 1）。</summary>
    public Task<List<Order>> FindBySkuAsync(string sku, CancellationToken ct) =>
        db.Orders
            .FromSql($"SELECT o.* FROM Orders o WHERE EXISTS (SELECT 1 FROM OrderLines l WHERE l.OrderId = o.Id AND l.Sku = {sku})")
            .AsNoTracking()
            .OrderBy(o => o.Id)
            .Take(PageSize)
            .ToListAsync(ct);
}
