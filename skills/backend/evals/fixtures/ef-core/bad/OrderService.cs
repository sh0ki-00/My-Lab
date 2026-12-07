// 負例: 問い合わせと書き込みの誤りを並べた。直さない
using Microsoft.EntityFrameworkCore;

public class OrderService(ShopDbContext db)
{
    public IQueryable<Order> BySku(string sku) =>
        db.Orders.FromSqlRaw($"SELECT * FROM Orders WHERE Sku = '{sku}'");

    public List<Order> Paid() => db.Orders.ToList().Where(o => o.Status == "paid").ToList();

    public Task<List<Order>> Page(int page, CancellationToken ct) =>
        db.Orders.Include(o => o.Lines).Include(o => o.Payments).Skip(page * 20).Take(20).ToListAsync();

    public async Task SaveAll(List<Order> orders, CancellationToken ct)
    {
        foreach (var order in orders)
        {
            db.Orders.Add(order);
            db.SaveChanges();
        }

        await db.Orders.Where(o => o.Status == "old").ExecuteDeleteAsync(ct);
        try
        {
            await db.SaveChangesAsync(ct);
        }
        catch (DbUpdateConcurrencyException)
        {
        }
    }

    public async Task Move(CancellationToken ct)
    {
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        await db.SaveChangesAsync(ct);
        await tx.CommitAsync(ct);
    }
}
