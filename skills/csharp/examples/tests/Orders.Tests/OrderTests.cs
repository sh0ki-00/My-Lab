using Shop.Orders;
using Xunit;

namespace Shop.Orders.Tests;

/// <summary>1 つの試験で動かす操作は 1 つ。分岐と繰り返しは書かず、例は Theory の行に並べる（試験の決まり 1・2）。</summary>
public sealed class OrderTests
{
    private static readonly DateTimeOffset PlacedAt = new(2026, 12, 7, 9, 0, 0, TimeSpan.Zero);

    [Fact]
    public void TotalYen_SumsEveryLine()
    {
        Order order = NewOrder(OrderStatus.Placed, new OrderLine("PEN", 3, 100m), new OrderLine("INK", 1, 250m));

        decimal total = order.TotalYen;

        Assert.Equal(550m, total);
    }

    [Theory]
    [InlineData(OrderStatus.Placed, "受付済み")]
    [InlineData(OrderStatus.Cancelled, "取り消し")]
    public void Label_NamesEachStatus(OrderStatus status, string expected)
    {
        Order order = NewOrder(status);

        Assert.Equal(expected, order.Label);
    }

    [Theory]
    [InlineData("GIFT-1", true)]
    [InlineData("gift-1", false)]
    public void IsGiftCode_ComparesOrdinally(string code, bool expected)
    {
        Assert.Equal(expected, OrderService.IsGiftCode(code));
    }

    private static Order NewOrder(OrderStatus status, params OrderLine[] lines) => new()
    {
        Id = 1,
        Status = status,
        PlacedAt = PlacedAt,
        Lines = lines,
    };
}
