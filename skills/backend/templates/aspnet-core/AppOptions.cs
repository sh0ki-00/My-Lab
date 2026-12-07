using System.ComponentModel.DataAnnotations;

namespace App;

/// <summary>appsettings.json の App の節。欄を足したら、検証の属性も付ける。秘密の欄はここに置かない。</summary>
public sealed class AppOptions
{
    public const string Section = "App";

    [Required, MinLength(1)]
    public string[] CorsOrigins { get; init; } = [];
}
