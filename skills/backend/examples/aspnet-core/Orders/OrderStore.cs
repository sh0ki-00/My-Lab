using System.Collections.Concurrent;

namespace Shop.Api.Orders;

public interface IOrderStore
{
    Task<Order?> FindAsync(long id, CancellationToken ct);

    Task<Order> AddAsync(string ownerId, OrderCreate input, CancellationToken ct);
}

/// <summary>完成例のための、メモリの中の置き場。本物は EF Core の段（examples/ef-core）の形で書く。</summary>
public sealed class InMemoryOrderStore : IOrderStore
{
    private const long UnitPriceYen = 1200; // 架空の単価
    private readonly ConcurrentDictionary<long, Order> _orders = new();
    private long _next;

    public Task<Order?> FindAsync(long id, CancellationToken ct) =>
        Task.FromResult(_orders.TryGetValue(id, out var order) ? order : null);

    public Task<Order> AddAsync(string ownerId, OrderCreate input, CancellationToken ct)
    {
        var order = new Order
        {
            Id = Interlocked.Increment(ref _next),
            OwnerId = ownerId,
            TotalYen = input.Lines.Sum(line => line.Quantity * UnitPriceYen),
        };
        _orders[order.Id] = order;
        return Task.FromResult(order);
    }
}
