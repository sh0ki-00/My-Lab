// 負例: dotnet ef が作った改名の下書きを、そのまま残した。列のデータが消える。直さない
using Microsoft.EntityFrameworkCore.Migrations;

public partial class RenameCustomerName : Migration
{
    protected override void Up(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.DropColumn(name: "Name", table: "Customers");
        migrationBuilder.AddColumn<string>(name: "FullName", table: "Customers", nullable: true);
    }

    protected override void Down(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.DropColumn(name: "FullName", table: "Customers");
        migrationBuilder.AddColumn<string>(name: "Name", table: "Customers", nullable: true);
    }
}
