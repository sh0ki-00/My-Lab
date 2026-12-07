using Microsoft.EntityFrameworkCore.Migrations;

namespace Shop.Data.Migrations;

/// <summary>
/// Customers.Name を FullName に改名する。dotnet ef が作った下書きは DropColumn と AddColumn だったので、
/// データが消えないよう RenameColumn に書き直した（決まり 9）。
/// </summary>
public partial class RenameCustomerName : Migration
{
    protected override void Up(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.RenameColumn(name: "Name", table: "Customers", newName: "FullName");
    }

    protected override void Down(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.RenameColumn(name: "FullName", table: "Customers", newName: "Name");
    }
}
