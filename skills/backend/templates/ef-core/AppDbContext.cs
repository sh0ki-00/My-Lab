// EF Core の DbContext の雛形。決まりの番号は skills/backend/references/ef-core.md の 2 節と同じ。
// 登録は AddDbContext の既定（Scoped）のまま。接続文字列は設定から読み、EnableSensitiveDataLogging は開発の環境だけ。
using Microsoft.EntityFrameworkCore;

namespace App.Data;

public sealed class AppDbContext(DbContextOptions<AppDbContext> options) : DbContext(options)
{
    public DbSet<Item> Items => Set<Item>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<Item>(item =>
        {
            item.Property(i => i.Name).HasMaxLength(100);
            item.Property(i => i.Version).IsRowVersion(); // 決まり 10
        });
    }
}

public sealed class Item
{
    public long Id { get; set; }
    public required string Name { get; set; }
    public byte[] Version { get; set; } = [];
}
