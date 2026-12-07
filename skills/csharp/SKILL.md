---
name: csharp
description: C# を、型と設定で誤りを止める書き方で書く。Directory.Build.props に Nullable の有効、警告を誤りにする設定、解析器の段、ロックファイルを置き、global.json で SDK の版を固定し、.editorconfig で解析器の規則を警告に上げる。#nullable disable と null でないと言い張る ! を足さず、async void を書かず、Task を .Result と .Wait() で待たず、throw ex; と空の catch を書かず、SQL と命令の引数を外の値の連結で組まない。BinaryFormatter と TypeNameHandling を使わず、XML は DTD を止めて読み、警告を黙らせるときは番号と理由を書く。値を運ぶ型は record と required で書き、switch 式の網羅の警告を黙らせない。試験は xUnit・NUnit・MSTest で分岐と待ちを書かず、EF Core の InMemory を本物の DB の代わりにしない。csharp-check が git diff の足した行を C# の字句で読み、.csproj と設定の中身を読む。dotnet build は対象のツリーのコードを動かせるので回さない。Use when writing or reviewing C# code (.cs files), setting up a .csproj, Directory.Build.props, global.json or .editorconfig, enabling nullable reference types, choosing analyzer levels, or writing xUnit, NUnit or MSTest tests. Triggers: C#, c#, csharp, .cs, .csproj, Directory.Build.props, nullable, nullable 参照型, async void, csharp-check, xUnit, NUnit, MSTest, record, required.
---

# csharp — 型と設定で誤りを止め、差分の行を csharp-check で確かめる

## いつ使うか

C# のコードを書くとき、直すとき、レビューするときに使う。`.csproj`・`Directory.Build.props`・`global.json`・`.editorconfig` を置くときや、nullable 参照型を有効にする依頼も同じである。ASP.NET Core と EF Core の実装は `backend` の手順の中から、このスキルを開く。試験を書くときは `tdd` の手順と一緒に開く。

## 先に読むもの

- `references/cs-rules.md`（18 の決まりと型の使い方 6 つ、推す設定の全文、C# の版による切り替え、検査の範囲）。
- `references/cs-tests.md`（試験の 9 の決まりと、試験のライブラリの注意）。
- `templates/` の 3 つ（`Directory.Build.props`・`global.json`・`.editorconfig`）と `examples/cs-example.md`（完成例の説明。本体は `examples/src/` と `examples/tests/`）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. null の扱いが型に出ているか。`string?` と `string` を分け、`!` で黙らせずに確かめてから使う。
2. 非同期の流れが切れていないか。Task を返して await で待ち、CancellationToken を先へ渡す。
3. 外から来た値が、SQL・命令・逆シリアル化・XML に、そのまま届いていないか。
4. 警告を黙らせている所（`#pragma warning disable`、SuppressMessage、`csharp-check-ok`）に、番号と理由があるか。
5. 古いコードを直していないか。検査の既定は差分の行だけで、依頼の外のファイルは変えない。
6. 回していない道具の結果を書いていないか。dotnet build を回していないなら「ビルドは回していない」と書く。

## 手順

1. 対象のツリーに `Directory.Build.props` があるかを見る。無ければ `templates/` の 3 つを写す。あれば、依頼の範囲に設定の変更が入るかを確かめてから、欠けた設定だけを足す。終わりの印: Nullable が enable で、警告を誤りにする設定と AnalysisLevel がある。古い TFM（ターゲット フレームワーク。net481 や netstandard2.0）の扱いは、`cs-rules.md` の 6 節で決める。
2. 型から書く。値を運ぶ型は `record` と `required`、状態は値 0 に名前のある `enum`、集まりは読み取り専用の型で出す。`switch` 式は全部の値を書く。
3. 実装する。Task は await で待ち、時刻は `TimeProvider` から取る。外の API は `IHttpClientFactory` で呼び、SQL は引数で、命令は `ArgumentList` で渡す。例外は型を絞って受け、投げ直しは `throw;` と書く。
4. 試験を書く。`cs-tests.md` の 9 の決まりに従い、分岐と待ちを書かず、例は Theory の行に並べる。統合の試験は本物と同じ DB で回す。
5. 検査を通す。`bash skills/csharp/scripts/csharp-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。他のプロジェクトでは `tmp/skills/csharp/scripts/` の下を使う。終わりの印: `RESULT: PASS csharp-check`。WARN は、直すか、直さない理由を報告に書く。
6. 暗号の決まり（12 と 13）は `crypto-check` が見る。差分の行の書き方は `code-check`、秘密の値の混入は `secret-scan` が見る。差分に暗号の呼び出しがあれば、`crypto` のスキルを開く。
7. INFO の行（[道具] と [設定]）をそのまま報告に写し、ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コードと設定の 3 つ | リポジトリ（依頼で決まった置き場） | 呼んだ役割（`backend` など）、レビューの人 |
| csharp-check の RESULT と INFO の行 | 完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| dotnet build を回す提案と、試験のライブラリの入れ替え | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に `.cs` か `.csproj` があれば同じ csharp-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- `#nullable disable` と、null でないと言い張る `!` を足すこと。要るときは `csharp-check-ok: <理由>` の注釈を付け、理由の無いまま通さない。
- 番号と理由の無い `#pragma warning disable` と、Justification の無い SuppressMessage を書くこと。網羅の警告（CS8509・CS8524）は、`#pragma` と `.editorconfig` では、`//` の理由があっても FAIL になる。検査を通る書き方は、Justification つきの SuppressMessage と `csharp-check-ok` の注釈の 2 つで、その理由は人が確かめる。
- `BinaryFormatter` と、`None` 以外の `TypeNameHandling` を使うこと。
- 検査を通すために、依頼の外の古いコードを直すこと。`--all` の結果を、差分の結果として報告すること。
- 承認なしに、対象のツリーで dotnet build・dotnet format・dotnet test を回すこと。回していないのに「ビルドが通る」と書くこと。

## 提出前の確認

1. `bash skills/csharp/scripts/csharp-check.sh --base <ブランチ> <ディレクトリ>` が PASS。FAIL の決まりは `cs-rules.md` の 2・3・5 節と `cs-tests.md` の 2・3 節の表にあり、ほかに [base] と [対象] がある。
2. WARN（設定、HttpClient、文化、時刻、部品、試験の共有、統合の試験、カバレッジ）を直したか、直さない理由を書いた。
3. INFO の行（dotnet を回さない旨と、古い系統で nullable の決まりを外した旨）を、報告にそのまま写した。
4. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
