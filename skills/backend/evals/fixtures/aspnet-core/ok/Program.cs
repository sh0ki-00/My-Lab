// 正例: 誤って落ちてはいけない書き方。文字列とコメントの中の語も並べた
// app.UseDeveloperExceptionPage(); new HttpClient(); builder.Services.BuildServiceProvider();
using Microsoft.AspNetCore.Authorization;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddAuthorizationBuilder()
    .SetFallbackPolicy(new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build());
builder.Services.AddValidation();
builder.Services.AddProblemDetails();
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p.WithOrigins("https://shop.example").AllowCredentials()));
builder.Services.AddHttpClient<RateClient>().AddStandardResilienceHandler();
builder.Services.AddOptions<ShopOptions>().BindConfiguration("Shop").ValidateDataAnnotations().ValidateOnStart();
builder.Services.AddRateLimiter(o => o.RejectionStatusCode = StatusCodes.Status429TooManyRequests);
var app = builder.Build();
if (app.Environment.IsDevelopment())
{
    app.UseDeveloperExceptionPage();
    app.MapOpenApi();
}
app.UseExceptionHandler();
app.UseRouting();
app.UseCors();
app.UseAuthentication();
app.UseAuthorization();
app.MapGet("/v1/help", () => "AllowAnyOrigin().AllowCredentials() と [AllowAnonymous] は使わない");
app.MapGet("/v1/log", (ILogger<Program> log) =>
{
    log.LogInformation("order {OrderId} saved", 7); /* log.LogInformation($"{x}"); */
    return @"KnownProxies.Clear() DisableRequestSizeLimit";
});
app.Run();
