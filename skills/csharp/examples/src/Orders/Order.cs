namespace Shop.Orders;

/// <summary>注文の状態。値 0 に名前を置き、初期値が名前の無い値にならないようにする（決まり 18）。</summary>
public enum OrderStatus
{
    None = 0,
    Placed = 1,
    Shipped = 2,
    Cancelled = 3,
}

/// <summary>注文の明細。値を運ぶだけなので record にし、欄を変えられない形にする（T1）。</summary>
public sealed record OrderLine(string Sku, int Quantity, decimal UnitPriceYen);

/// <summary>注文。必ず要る欄に required を付ける（T2）。集まりは読み取り専用で出す（T6）。</summary>
public sealed record Order
{
    public required long Id { get; init; }
    public required OrderStatus Status { get; init; }
    public required DateTimeOffset PlacedAt { get; init; }
    public required IReadOnlyList<OrderLine> Lines { get; init; }

    public decimal TotalYen => Lines.Sum(line => line.UnitPriceYen * line.Quantity);

    /// <summary>switch 式は全部の値を書き、網羅の警告を黙らせない（T4）。</summary>
    public string Label => Status switch
    {
        OrderStatus.None => "下書き",
        OrderStatus.Placed => "受付済み",
        OrderStatus.Shipped => "発送済み",
        OrderStatus.Cancelled => "取り消し",
        _ => throw new InvalidOperationException($"知らない状態: {Status}"),
    };
}
