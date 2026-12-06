# 完成例: 古いログをまとめ、作業の状態を数えるスクリプト

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた、シェルスクリプトの完成例 2 本です。古いログをまとめる例と、状態ごとの件数を数える例です。
> 2. 消す先は `${dir:?}` で止め、一時ファイルは mktemp と trap で片付け、日本語を比べる awk は `LC_ALL=C` で回します。
> 3. この置き場は sh-check の `--all` で FAIL 0・WARN 0 です。shellcheck（シェルの静的検査の道具）は、回しても止めても通ります。

## 1. ファイルと決まりの対応

完成例の 2 本の .sh が、どの決まりの見本かを表にしました。決まりの番号は、`../references/sh-rules.md` の 2 節の表の番号と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `backup_logs.sh` | 14 日より古いログを 1 つのアーカイブにまとめ、元を消す | 1、2、4、5、6、7、8、9 |
| `count_status.sh` | タブ区切りの一覧から、状態ごとの件数を数える | 1、2、3、5、8、9 |

`backup_logs.sh` は、日の計算を `date -d` でなく `find -mtime` に任せるので、macOS と Linux の両方で動きます。ファイルの一覧は ls で読まず、find の `-print0` と xargs の `-0` で渡します。保存の日数の 14 は架空の値です。

`count_status.sh` は、状態の語を awk のプログラムに埋めず、`-v want="$status"` で渡したうえで、比べる awk に `LC_ALL=C` を付けます。決まり 10（100 行まで）は、2 本とも 40 行ほどに収まっていることが見本です。

## 2. 直す前と直したあと

直す前のコードは、空の変数でルートの下を消すおそれがあり、macOS では止まる書き方も含んでいました。

```bash
# 直す前: 空の変数で /old を消し、/tmp の決まった名前を使い、date -d は macOS で止まる
#!/bin/sh
dir=$1
cutoff=$(date -d '14 days ago' +%s)
ls $dir/*.log > /tmp/old-logs.txt
rm -rf $dir/old
```

直したあとの本体は `backup_logs.sh` にあり、要は 3 か所です。引数を `${1:?…}` で受け、一時ファイルを mktemp と trap で作り、消す先を `"${dest_dir:?}"` と書きます。直す前のコードは、sh-check の 5 つの決まりで落ちます。[1 行目]・[strict]・[空の変数]・[一時ファイル]・[移植] です。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。2026-12-06 にこの作業ツリーで回した出力で、shellcheck 0.11.0 が入った環境です。

```text
$ bash skills/shell/scripts/sh-check.sh --all skills/shell/examples
RESULT: PASS sh-check (FAIL 0、WARN 0、見た行 74、ファイル 2、範囲 全体)
$ SH_CHECK_NO_TOOLS=1 bash skills/shell/scripts/sh-check.sh --all skills/shell/examples
INFO [道具] shellcheck を回していない（入っていないか、SH_CHECK_NO_TOOLS=1）。字句の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS sh-check (FAIL 0、WARN 0、見た行 74、ファイル 2、範囲 全体)
```

動くことも、`../evals/run.sh` が毎回確かめます。`backup_logs.sh` は 2020 年の日付の old.log だけをまとめて new.log を残し、`count_status.sh` は `LC_ALL=en_US.UTF-8` の下でも「完了」を 2 件と数えました。ただ、Linux の上ではまだ回していないので、GNU のコマンドでの振る舞いは確かめていません。
