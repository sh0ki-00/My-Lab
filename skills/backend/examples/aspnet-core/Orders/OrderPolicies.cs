using System.Security.Claims;
using Microsoft.AspNetCore.Authorization;

namespace Shop.Api.Orders;

public static class OrderPolicies
{
    public const string Owner = "order-owner";
}

/// <summary>注文の持ち主だけを通す要件。</summary>
public sealed class OrderOwnerRequirement : IAuthorizationRequirement;

/// <summary>資源（Order）を受け取って判定する。判定はこの 1 か所に集める。</summary>
public sealed class OrderOwnerHandler : AuthorizationHandler<OrderOwnerRequirement, Order>
{
    protected override Task HandleRequirementAsync(
        AuthorizationHandlerContext context, OrderOwnerRequirement requirement, Order resource)
    {
        if (context.User.FindFirstValue(ClaimTypes.NameIdentifier) == resource.OwnerId)
        {
            context.Succeed(requirement);
        }

        return Task.CompletedTask;
    }
}
