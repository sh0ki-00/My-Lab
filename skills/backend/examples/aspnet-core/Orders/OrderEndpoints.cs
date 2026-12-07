using System.Security.Claims;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Http.HttpResults;

namespace Shop.Api.Orders;

public static class OrderEndpoints
{
    public const string RateLimit = "orders";

    public static IEndpointRouteBuilder MapOrderEndpoints(this IEndpointRouteBuilder routes)
    {
        var orders = routes.MapGroup("/v1/orders").RequireRateLimiting(RateLimit);
        orders.MapGet("/{id:long}", GetOrder);
        orders.MapPost("/", CreateOrder);
        return routes;
    }

    // 決まり 2: 資源を読んだあとで、持ち主かを AuthorizeAsync で確かめる。他人の注文は 404 で隠す
    private static async Task<Results<Ok<OrderOut>, NotFound>> GetOrder(
        long id, ClaimsPrincipal user, IOrderStore store, IAuthorizationService authz, CancellationToken ct)
    {
        var order = await store.FindAsync(id, ct);
        if (order is null)
        {
            return TypedResults.NotFound();
        }

        var allowed = await authz.AuthorizeAsync(user, order, OrderPolicies.Owner);
        return allowed.Succeeded ? TypedResults.Ok(OrderOut.From(order)) : TypedResults.NotFound();
    }

    private static async Task<Created<OrderOut>> CreateOrder(
        OrderCreate input, ClaimsPrincipal user, IOrderStore store, ILoggerFactory loggers, CancellationToken ct)
    {
        var owner = user.FindFirstValue(ClaimTypes.NameIdentifier)
            ?? throw new InvalidOperationException("認証の後なので、利用者の番号は必ずある");
        var order = await store.AddAsync(owner, input, ct);

        // 決まり 17: ログの文は定数。値は穴と引数で渡し、利用者の番号やメールは出さない
        loggers.CreateLogger(typeof(OrderEndpoints)).LogInformation(
            "Order {OrderId} created with {LineCount} lines", order.Id, input.Lines.Count);
        return TypedResults.Created($"/v1/orders/{order.Id}", OrderOut.From(order));
    }
}
