using System.Data.Common;

namespace Shop.Orders;

/// <summary>注文の置き場。SQL は引数で渡し、連結と補間で組まない（決まり 11）。</summary>
public sealed class OrderStore(DbDataSource dataSource)
{
    private const string FindStatusSql = "SELECT status FROM orders WHERE id = @id";

    public async Task<OrderStatus> FindStatusAsync(long id, CancellationToken cancellationToken)
    {
        await using DbCommand command = dataSource.CreateCommand(FindStatusSql);
        DbParameter parameter = command.CreateParameter();
        parameter.ParameterName = "@id";
        parameter.Value = id;
        command.Parameters.Add(parameter);
        object? found = await command.ExecuteScalarAsync(cancellationToken);
        return found is int status ? (OrderStatus)status : OrderStatus.None;
    }
}
