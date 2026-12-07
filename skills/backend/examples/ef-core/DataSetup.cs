using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace Shop.Data;

public static class DataSetup
{
    /// <summary>DbContext を登録する。接続文字列は設定から読み、ここには書かない（決まり 15）。</summary>
    public static IServiceCollection AddShopData(
        this IServiceCollection services, IConfiguration configuration, IHostEnvironment environment)
    {
        var connection = configuration.GetConnectionString("Shop")
            ?? throw new InvalidOperationException("ConnectionStrings:Shop が無い");

        // 決まり 7: 既定の Scoped のまま。決まり 11: 再試行つきの接続
        services.AddDbContext<ShopDbContext>(options =>
        {
            options.UseSqlServer(connection, sql => sql.EnableRetryOnFailure(maxRetryCount: 3));
            options.UseQuerySplittingBehavior(QuerySplittingBehavior.SplitQuery); // 決まり 3: 分けるのを既定にする
            if (environment.IsDevelopment())
            {
                options.EnableSensitiveDataLogging(); // 決まり 15: 開発の環境だけ
            }
        });
        return services;
    }
}
