// 負例: aspnet-check の決まりを、わざと破った起動のファイル。直さない
var builder = WebApplication.CreateBuilder(args);
builder.Services.AddAuthorization();
builder.Services.AddRazorPages();
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p.AllowAnyOrigin().AllowAnyHeader().AllowCredentials()));
builder.Services.Configure<ShopOptions>(builder.Configuration.GetSection("Shop"));
builder.Services.AddHttpClient<RateClient>();
builder.Services.AddRateLimiter(o => o.AddFixedWindowLimiter("fixed", w => w.PermitLimit = 10));
builder.Services.Configure<HostOptions>(o =>
    o.BackgroundServiceExceptionBehavior = BackgroundServiceExceptionBehavior.Ignore);
builder.Services.Configure<ForwardedHeadersOptions>(o => o.KnownProxies.Clear());
var provider = builder.Services.BuildServiceProvider();
var app = builder.Build();
app.UseDeveloperExceptionPage();
app.UseHsts();
app.UseAuthorization();
app.UseRouting();
app.UseCors();
app.MapOpenApi();
app.MapHealthChecks("/healthz");
app.MapRazorPages();
app.MapGet("/v1/orders/{id}", (int id) => id);
app.Run();
