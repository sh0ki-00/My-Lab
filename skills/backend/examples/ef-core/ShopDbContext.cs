using Microsoft.EntityFrameworkCore;
using Shop.Data.Orders;

namespace Shop.Data;

/// <summary>注文の DbContext。要求ごとに 1 つ作り、短く使う（決まり 7）。</summary>
public sealed class ShopDbContext(DbContextOptions<ShopDbContext> options) : DbContext(options)
{
    public DbSet<Order> Orders => Set<Order>();

    public DbSet<OrderLine> OrderLines => Set<OrderLine>();

    public DbSet<Customer> Customers => Set<Customer>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<Order>(order =>
        {
            order.Property(o => o.Status).HasMaxLength(16);
            order.Property(o => o.Version).IsRowVersion(); // 決まり 10: 同時に直される実体に同時実行トークン
            order.HasIndex(o => new { o.CustomerId, o.Id });
            order.HasMany(o => o.Lines).WithOne().HasForeignKey(l => l.OrderId).OnDelete(DeleteBehavior.Cascade);
        });
        modelBuilder.Entity<Customer>().Property(c => c.FullName).HasMaxLength(100);
    }
}
