// 負例: C# の支払い額の、直す前の形。code-check の evals が一時のディレクトリに写して回す。
namespace Shop.Billing;

public class OrderPrice
{
    // TODO: 割引の率を設定から読む
    public decimal Payable(Order order, bool disableDiscount)
    {
        var data = order.Items;
        if (order != null)
        {
            foreach (var item in data)
            {
                if (item.IsMember)
                {
                    if (!disableDiscount)
                    {
                        return item.PriceYen * 0.9m;
                    }
                }
            }
        }
        try
        {
            Audit(order);
        }
        catch (Exception)
        {
        }
        // Audit(order, verbose: true);
        Console.WriteLine(order);
        return 0m;
    }
}
