// 正例: 誤って落ちてはいけない書き方。文字列とコメントの中の語も並べた
// db.Database.EnsureCreated(); options.UseLazyLoadingProxies(); db.Orders.ToList().Where(o => true);
using Microsoft.EntityFrameworkCore;

public class ShopDbContext(DbContextOptions<ShopDbContext> options) : DbContext(options)
{
    public DbSet<Order> Orders => Set<Order>();
}

public class OrderService(ShopDbContext db)
{
    private const string ByIdSql = "SELECT * FROM Orders WHERE Id = {0}";
    private const string Help = "FromSqlRaw($\"… {id}\") と AddSingleton<ShopDbContext>() は使わない";

    public IQueryable<Order> ById(long id) => db.Orders.FromSqlRaw(ByIdSql, id);

    public IQueryable<Order> BySku(string sku) => db.Orders.FromSql($"SELECT * FROM Orders WHERE Sku = {sku}");

    public Task<List<Order>> Page(long afterId, CancellationToken ct) =>
        db.Orders.AsNoTracking()
            .Where(o => o.Id > afterId && o.Lines.Any(l => l.Quantity > 0))
            .Include(o => o.Lines)
            .OrderBy(o => o.Id)
            .Take(20)
            .ToListAsync(ct);

    public async Task<bool> Save(CancellationToken ct)
    {
        try
        {
            await db.SaveChangesAsync(ct);
            return true;
        }
        catch (DbUpdateConcurrencyException)
        {
            return false; /* catch (DbUpdateConcurrencyException) { } は書かない */
        }
    }
}
