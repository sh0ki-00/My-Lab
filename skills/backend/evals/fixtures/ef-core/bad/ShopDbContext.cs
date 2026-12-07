// 負例: efcore-check の決まりを、わざと破った設定。直さない
using Microsoft.EntityFrameworkCore;

public class ShopDbContext(DbContextOptions<ShopDbContext> options) : DbContext(options)
{
    public DbSet<Order> Orders => Set<Order>();
}

public static class Setup
{
    private static ShopDbContext? _shared;

    public static void Add(IServiceCollection services)
    {
        services.AddDbContext<ShopDbContext>(o => o
            .UseSqlServer("Server=db;User Id=app;Password=x1", sql => sql.EnableRetryOnFailure())
            .UseLazyLoadingProxies()
            .EnableSensitiveDataLogging());
        services.AddSingleton<ShopDbContext>();
    }

    public static void Start(ShopDbContext db) => db.Database.EnsureCreated();
}
