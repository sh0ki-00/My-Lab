using System.Diagnostics;
using System.Globalization;

namespace Shop.Orders;

/// <summary>注文の受付。時刻は TimeProvider から取り（決まり 7）、取り消しの合図は先へ渡す（決まり 16）。</summary>
public sealed class OrderService(OrderStore store, TimeProvider clock, IHttpClientFactory httpClients)
{
    public async Task<string> DescribeAsync(long id, CancellationToken cancellationToken)
    {
        OrderStatus status = await store.FindStatusAsync(id, cancellationToken);
        DateTimeOffset now = clock.GetUtcNow();
        return string.Create(CultureInfo.InvariantCulture, $"{id}:{status}:{now:yyyy-MM-dd}");
    }

    public static bool IsGiftCode(string code) => code.StartsWith("GIFT-", StringComparison.Ordinal);

    /// <summary>外の API は、名前つきの HttpClient で呼ぶ（決まり 4）。</summary>
    public async Task<string> FetchCarrierAsync(Uri tracking, CancellationToken cancellationToken)
    {
        HttpClient client = httpClients.CreateClient("carrier");
        return await client.GetStringAsync(tracking, cancellationToken);
    }

    /// <summary>外の値は ArgumentList に 1 つずつ足し、シェルを通さない（決まり 10）。</summary>
    public static ProcessStartInfo ExportCommand(string outputPath)
    {
        var start = new ProcessStartInfo { FileName = "pg_dump", UseShellExecute = false };
        start.ArgumentList.Add("--table=orders");
        start.ArgumentList.Add($"--file={outputPath}");
        return start;
    }

    /// <summary>受ける型を絞り、記録して投げ直す（決まり 5）。</summary>
    public static async Task<string> ReadNoteAsync(string path, CancellationToken cancellationToken)
    {
        try
        {
            return await File.ReadAllTextAsync(path, cancellationToken);
        }
        catch (FileNotFoundException error)
        {
            Trace.TraceWarning("注文のメモが無い: {0}", error.FileName);
            throw;
        }
    }
}
