// 読むだけの問い合わせの雛形。絞る・並べる・上限・射影を DB の側で済ませ、最後に Async の命令で読む。
using Microsoft.EntityFrameworkCore;

namespace App.Data;

public sealed record ItemRow(long Id, string Name);

public sealed class ItemQueries(AppDbContext db)
{
    public const int PageSize = 50;

    public Task<List<ItemRow>> ListAsync(long afterId, CancellationToken ct) =>
        db.Items
            .AsNoTracking()                  // 決まり 4
            .Where(i => i.Id > afterId)      // 決まり 13: 読み込む前に絞る
            .OrderBy(i => i.Id)              // 決まり 12: 一意の列で並べる
            .Take(PageSize)
            .Select(i => new ItemRow(i.Id, i.Name))
            .ToListAsync(ct);                // 決まり 14
}
