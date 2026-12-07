// 正例: Down の中の DropColumn は、Up で足した列を戻すだけなので落とさない
using Microsoft.EntityFrameworkCore.Migrations;

public partial class AddNote : Migration
{
    protected override void Up(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.AddColumn<string>(name: "Note", table: "Orders", nullable: true);
    }

    protected override void Down(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.DropColumn(name: "Note", table: "Orders");
    }
}
