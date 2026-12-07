using System.ComponentModel.DataAnnotations;

namespace Shop.Api;

/// <summary>appsettings.json の Shop の節。起動の時に検証し、欠けていればアプリが立ち上がらない（決まり 12）。</summary>
public sealed class ShopOptions
{
    public const string Section = "Shop";

    [Required, MinLength(1)]
    public string[] CorsOrigins { get; init; } = [];

    [Required]
    public Uri RateApi { get; init; } = null!;

    [Required]
    public string TrustedProxy { get; init; } = "";
}
