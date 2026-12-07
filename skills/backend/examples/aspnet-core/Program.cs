using System.Net;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Cors.Infrastructure;
using Microsoft.AspNetCore.HttpOverrides;
using Microsoft.Extensions.Options;
using Shop.Api;
using Shop.Api.Orders;
using Shop.Api.Rates;

var builder = WebApplication.CreateBuilder(args);

// 決まり 12: 設定は型に束ね、起動の時に確かめる
builder.Services.AddOptions<ShopOptions>()
    .BindConfiguration(ShopOptions.Section)
    .ValidateDataAnnotations()
    .ValidateOnStart();

// 決まり 1: 既定は要認証。公開のエンドポイントだけ、理由を付けて AllowAnonymous にする
builder.Services.AddAuthentication().AddJwtBearer();
builder.Services.AddAuthorizationBuilder()
    .SetFallbackPolicy(new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build())
    .AddPolicy(OrderPolicies.Owner, policy => policy.AddRequirements(new OrderOwnerRequirement()));
builder.Services.AddSingleton<IAuthorizationHandler, OrderOwnerHandler>();

// 決まり 5 と 6: 入力の検証と、problem+json のエラー
builder.Services.AddValidation();
builder.Services.AddProblemDetails();
builder.Services.AddOpenApi();

// 決まり 7: 許す origin を設定から読んで並べる。資格情報を送るので、* は使わない
builder.Services.AddCors();
builder.Services.AddOptions<CorsOptions>()
    .Configure<IOptions<ShopOptions>>((cors, shop) => cors.AddDefaultPolicy(policy => policy
        .WithOrigins(shop.Value.CorsOrigins)
        .WithMethods("GET", "POST")
        .WithHeaders("Authorization", "Content-Type", "Idempotency-Key")
        .AllowCredentials()));

// 決まり 10: 前に立つプロキシの IP だけを信じる
builder.Services.AddOptions<ForwardedHeadersOptions>()
    .Configure<IOptions<ShopOptions>>((forwarded, shop) =>
    {
        forwarded.ForwardedHeaders = ForwardedHeaders.XForwardedFor | ForwardedHeaders.XForwardedProto;
        forwarded.KnownProxies.Add(IPAddress.Parse(shop.Value.TrustedProxy));
    });

// 決まり 15: HttpClient は IHttpClientFactory で作り、再試行を付ける
builder.Services.AddHttpClient<RateClient>((services, client) =>
        client.BaseAddress = services.GetRequiredService<IOptions<ShopOptions>>().Value.RateApi)
    .AddStandardResilienceHandler();

// 決まり 16: レート制限の拒否は 429 で返す
builder.Services.AddRateLimiter(options =>
{
    options.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    options.AddFixedWindowLimiter(OrderEndpoints.RateLimit, window =>
    {
        window.PermitLimit = 60;
        window.Window = TimeSpan.FromMinutes(1);
    });
});
builder.Services.AddHealthChecks();
builder.Services.AddSingleton<IOrderStore, InMemoryOrderStore>();

var app = builder.Build();

app.UseForwardedHeaders();
app.UseExceptionHandler();
app.UseStatusCodePages();

// 決まり 18: 契約の文書は開発の環境だけで出す
if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

// 決まり 3: UseRouting、UseCors、UseAuthentication、UseAuthorization の順
app.UseRouting();
app.UseCors();
app.UseAuthentication();
app.UseAuthorization();
app.UseRateLimiter();

app.MapOrderEndpoints();
// aspnet-check-ok: ヘルスチェックは認証の前に呼ばれる。管理のネットワークのポートだけに絞る
app.MapHealthChecks("/healthz").RequireHost("*:8081").AllowAnonymous();

app.Run();
