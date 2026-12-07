#nullable disable
#pragma warning disable CA2000
using System.Diagnostics;
using System.Runtime.Serialization.Formatters.Binary;
using System.Xml;

namespace Shop;

public sealed class CartService
{
    public async void Save() { await Task.Yield(); }

    public int Count(Task<int> pending) => pending.Result;

    public string Fetch(Uri uri)
    {
        using var client = new HttpClient();
        return client.GetStringAsync(uri).GetAwaiter().GetResult();
    }

    public void Load(string path)
    {
        try { File.ReadAllText(path); }
        catch (IOException error) { throw error; }
    }

    public bool IsGift(string code) => code.StartsWith("GIFT");

    public DateTime Now() => DateTime.Now;

    public object Formatter() => new BinaryFormatter();

    public void ReadXml(XmlReaderSettings settings) { settings.DtdProcessing = DtdProcessing.Parse; }

    public void Export(string table) { Process.Start("pg_dump", "--table=" + table); }

    public string FindSql(int id) => $"SELECT * FROM carts WHERE id = {id}";
}
