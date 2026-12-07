// ASP.NET Core の Minimal API の雛形。決まりの番号は skills/backend/references/aspnet-core.md の 2 節と同じ。
// 経路は MapGroup で足し、入力は専用の record で受ける。資源を読んだら AuthorizeAsync で持ち主を確かめる。
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Cors.Infrastructure;
using Microsoft.Extensions.Options;
using App;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddOptions<AppOptions>()            // 決まり 12
    .BindConfiguration(AppOptions.Section)
    .ValidateDataAnnotations()
    .ValidateOnStart();

builder.Services.AddAuthentication().AddJwtBearer(); // 決まり 1
builder.Services.AddAuthorizationBuilder()
    .SetFallbackPolicy(new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build());

builder.Services.AddValidation();                    // 決まり 5
builder.Services.AddProblemDetails();                // 決まり 6
builder.Services.AddOpenApi();

builder.Services.AddCors();                          // 決まり 7
builder.Services.AddOptions<CorsOptions>()
    .Configure<IOptions<AppOptions>>((cors, app) => cors.AddDefaultPolicy(policy => policy
        .WithOrigins(app.Value.CorsOrigins)
        .WithMethods("GET", "POST")
        .WithHeaders("Authorization", "Content-Type")));

builder.Services.AddRateLimiter(options =>           // 決まり 16
    options.RejectionStatusCode = StatusCodes.Status429TooManyRequests);
builder.Services.AddHealthChecks();

var app = builder.Build();

app.UseExceptionHandler();
app.UseStatusCodePages();
if (app.Environment.IsDevelopment())                 // 決まり 18
{
    app.MapOpenApi();
}

app.UseRouting();                                    // 決まり 3
app.UseCors();
app.UseAuthentication();
app.UseAuthorization();
app.UseRateLimiter();

var api = app.MapGroup("/v1");
api.MapGet("/me", (System.Security.Claims.ClaimsPrincipal user) => TypedResults.Ok(new { user.Identity!.Name }));

// aspnet-check-ok: ヘルスチェックは認証の前に呼ばれる。管理のネットワークのポートだけに絞る
app.MapHealthChecks("/healthz").RequireHost("*:8081").AllowAnonymous();

app.Run();
