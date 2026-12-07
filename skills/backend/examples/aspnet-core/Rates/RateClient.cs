using System.Net.Http.Json;

namespace Shop.Api.Rates;

/// <summary>為替の API の型つきの呼び手。HttpClient は IHttpClientFactory が作って渡す（決まり 15）。</summary>
public sealed class RateClient(HttpClient http)
{
    public async Task<decimal> GetJpyRateAsync(string currency, CancellationToken ct)
    {
        var rate = await http.GetFromJsonAsync<RateOut>($"v1/rates/{Uri.EscapeDataString(currency)}", ct);
        return rate?.Jpy ?? throw new InvalidOperationException("為替の API が率を返さなかった");
    }

    private sealed record RateOut(decimal Jpy);
}
