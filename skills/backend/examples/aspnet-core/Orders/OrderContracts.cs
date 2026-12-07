using System.ComponentModel.DataAnnotations;

namespace Shop.Api.Orders;

// 決まり 4: 入力は専用の型で受ける。DB の実体（Order）には束縛しないので、持ち主と状態の欄は書き換えられない

/// <summary>注文の 1 行の入力。</summary>
public sealed record OrderLineIn([Required, StringLength(32)] string Sku, [Range(1, 99)] int Quantity);

/// <summary>注文を作る入力。行は 1〜50 行。</summary>
public sealed record OrderCreate([Required, MinLength(1), MaxLength(50)] IReadOnlyList<OrderLineIn> Lines);

/// <summary>応答の形。原価と持ち主の欄は返さない。</summary>
public sealed record OrderOut(long Id, string Status, long TotalYen)
{
    public static OrderOut From(Order order) => new(order.Id, order.Status, order.TotalYen);
}

/// <summary>保存する注文。金額は円の整数で持つ。</summary>
public sealed class Order
{
    public long Id { get; init; }
    public required string OwnerId { get; init; }
    public string Status { get; set; } = "received";
    public long TotalYen { get; init; }
    public long CostYen { get; init; }
}
