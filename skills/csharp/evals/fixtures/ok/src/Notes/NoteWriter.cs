namespace Notes;

// このメモは、決まりの語を文字列とコメントにだけ書く: async void、throw ex;、.Result、DateTime.Now。
public sealed class NoteWriter
{
    private const string Help = "BinaryFormatter と new HttpClient() は使わない。SELECT * FROM t の例";

    /* #nullable disable と #pragma warning disable は、ここではコメントの中にある */
    public string ResultText { get; } = Help;

    public string Describe(string? name) => name != null && !string.IsNullOrEmpty(name) ? name : "無名";

    public async void OnSaved(object? sender, EventArgs e) => await Task.Yield();

    // csharp-check-ok: 古い部品が同期の API しか持たず、呼び出し元も同期のため
    public int Legacy(Task<int> pending) => pending.Result;
}
