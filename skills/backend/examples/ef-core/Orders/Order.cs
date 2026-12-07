namespace Shop.Data.Orders;

/// <summary>注文。金額は円の整数で持つ。</summary>
public sealed class Order
{
    public long Id { get; set; }
    public long CustomerId { get; set; }
    public string Status { get; set; } = "received";
    public long TotalYen { get; set; }
    public DateTimeOffset CreatedAt { get; set; }
    public byte[] Version { get; set; } = [];
    public List<OrderLine> Lines { get; } = [];
}

public sealed class OrderLine
{
    public long Id { get; set; }
    public long OrderId { get; set; }
    public required string Sku { get; set; }
    public int Quantity { get; set; }
}

public sealed class Customer
{
    public long Id { get; set; }
    public required string FullName { get; set; }
}

/// <summary>一覧の 1 行。読むだけなので、要る列だけを射影する（決まり 4）。</summary>
public sealed record OrderRow(long Id, string Status, long TotalYen, int LineCount);
