# MCP の設定の完成例

> **3 行でわかる要約**
> 1. 同じ置き場の `mcp.json` は、mcp-config-check を FAIL も WARN も無しで通る MCP の設定の完成例です。
> 2. 手元で起こすサーバーは版を 1 つに決め、秘密は環境変数を指し、遠くのサーバーは https でつなぎます。
> 3. 名前と URL と版はすべて架空です。決まりの本体は architect のスキルの参考資料 `agents-and-mcp.md` の 6 節にあります。

## 用語

設定の読み方に要る言葉をまとめます。

| 用語 | 意味 |
|---|---|
| MCP | AI に外の道具をつなぐ決まり（Model Context Protocol）。道具を出す側を MCP サーバーと呼ぶ |
| npx と uvx | パッケージを取ってきて、その場で起こす道具。npx は Node.js、uvx は Python の物 |
| 版の固定 | 起こすパッケージの版を 1 つに決めること。決めないと、配布元が差し替えた中身がそのまま動く |
| 環境変数を指す形 | 値を設定に書かず、`${名前}` で環境変数から読ませる書き方 |

## サーバーごとの書き方

サーバーは 4 つで、どれも決まりの 9 と 10 を守ります。決まりの番号は参考資料の 2 節の表の番号です。

| サーバー | 書き方 | 守っている決まり |
|---|---|---|
| orders | npx で、版を 2.3.1 に決めて起こす。トークンは環境変数 ORDERS_API_TOKEN を指す | 9（版の固定）、10（秘密の直書き） |
| docs | uvx の --from で、版を 0.9.1 に決める。渡すディレクトリは ./docs だけ | 9（版の固定とファイルの許し） |
| mail | 遠くのサーバーで、https でつなぐ。Authorization の値は環境変数 MAIL_MCP_TOKEN を指す | 10（遠くの宛先と秘密の直書き） |
| local-dev | 手元（localhost）の開発用のサーバー。手元なので http を許す | 10（遠くの宛先） |

## 確かめ方

次の命令で、完成例と負例を検査します。完成例は通り、負例は 5 つの決まりの名前で落ちます。

```bash
bash skills/security/scripts/mcp-config-check.sh skills/security/examples/mcp-config/mcp.json
bash skills/security/scripts/mcp-config-check.sh skills/security/evals/fixtures/mcp-config/bad/mcp.json
```

1 行目の期待は `RESULT: PASS mcp-config-check` です。2 行目は FAIL で、版の固定・秘密の直書き・遠くの宛先・ファイルの許し・特権の 5 つが出ます。
