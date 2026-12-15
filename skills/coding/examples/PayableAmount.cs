// 完成例: payable.ts と同じ支払い額を、C# で書いた形。code-check の C# の字句で FAIL 0 件・WARN 0 件になる。
// 割引の率は営業の決めで変わるので、名前を付けて 1 か所に置く。
namespace Shop.Billing;

using System;
using System.Collections.Generic;
using System.Linq;

public enum CustomerKind
{
    Guest = 0,
    Member = 2,
}

public sealed record LineItem(string Sku, decimal PriceYen);

public sealed record Cart(CustomerKind Kind, IReadOnlyList<LineItem> Items);

public static class PayableAmount
{
    private const decimal MemberDiscountRate = 0.1m;
    private static readonly TimeSpan PriceCacheLifetime = TimeSpan.FromMinutes(15);

    #region 支払い額

    /// <summary>割引を引いた支払い額（円）。明細が無ければ 0 を返す。</summary>
    public static decimal PayableYen(Cart cart)
    {
        ArgumentNullException.ThrowIfNull(cart);
        if (cart.Items.Count == 0)
        {
            return 0m;
        }

        var totalYen = cart.Items.Sum(item => item.PriceYen);
        return cart.Kind switch
        {
            CustomerKind.Guest => totalYen,
            CustomerKind.Member => totalYen * (1 - MemberDiscountRate),
            _ => throw new ArgumentOutOfRangeException(nameof(cart), $"知らない客の種類 {cart.Kind} と 42"),
        };
    }

    #endregion

    // TODO(tanaka): 送料の計算を足す
    public static bool IsCacheFresh(DateTimeOffset pricedAt, TimeProvider clock)
    {
        try
        {
            return clock.GetUtcNow() - pricedAt < PriceCacheLifetime;
        }
        catch (ArgumentOutOfRangeException)
        {
            // 時計が大きく戻ったときは、古いと見て価格を取り直す。上の処理に知らせるため投げ直す
            throw;
        }
    }

    public static string Label(Cart cart) => @"支払い ""data"" と tmp は文字列の中";
}
