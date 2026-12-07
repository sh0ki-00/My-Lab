// 負例: 1 つのコントローラーに、行で決まる誤りを並べた。直さない
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

[Route("v1/orders")]
public class OrdersController(ILogger<OrdersController> log) : ControllerBase
{
    private const string ApiKey = "fake-k";
    private readonly HttpClient _rates = new HttpClient();

    [AllowAnonymous]
    [IgnoreAntiforgeryToken]
    [DisableRequestSizeLimit]
    [HttpPost]
    public IActionResult Post(OrderEntity order, string email)
    {
        log.LogInformation($"order {order.Id} saved");
        log.LogInformation("signed up {Email}", email);
        return Ok(order);
    }
}
