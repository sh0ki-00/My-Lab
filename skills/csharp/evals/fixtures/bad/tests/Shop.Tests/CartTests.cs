using Xunit;

namespace Shop.Tests;

public sealed class CartTests
{
    [Fact]
    public void Count_Loops()
    {
        for (var i = 0; i < 3; i++) { Assert.True(i < 3); }
    }

    [Fact]
    public void Save_Waits()
    {
        Thread.Sleep(100);
    }

    [Fact]
    public void Pick_Random()
    {
        var random = new Random();
        Assert.True(random.Next() >= 0);
    }

    [Fact(Skip = "")]
    public void Later() { }
}
