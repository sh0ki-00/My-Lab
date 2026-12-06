# samples/api

samples/api は、見本の EC サイトの管理画面が読む注文 API を、手元で立てて試すための見本です。Python の標準のライブラリ（http.server と sqlite3）だけで動くので、ほかの部品を入れずに試せます。

## 動かし方

Python 3 が入っていれば、My-Lab の作業ツリーの一番上で次の 2 つの命令を打ちます。1 つ目で試験を回し、2 つ目で API を立てます。

```sh
python3 -I samples/api/test_orders_api.py
python3 samples/api/server.py --port 8080
```

- 期待結果: 試験の最後の行が「RESULT: PASS samples/api の試験」で始まる。
- 期待結果: API を立てると、標準エラーに「見本の注文 API: http://127.0.0.1:8080/v1/orders（29 件）」が出る。

立てたあとは、別のターミナルから、鍵を付けずに一覧を読みます。API が待ち受けていれば、鍵の無い要求には 401（認証が要るという応答の番号）を返します。

```sh
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/v1/orders
```

- 期待結果: 401 の 1 行が出る。

中身を読むときは、立てたときに標準出力へ出る見本の鍵を使います。鍵は立てるたびに作り直す作り物で、Authorization の欄に Bearer を付けて渡します。止めるときは、立てたターミナルで Ctrl+C を押します。

## 置き場の地図

初めて読む人は、上の行から開いてください。契約を先に読んでおくと、本体のどの関数がどの応答を返すかを追えます。

| 置き場 | 中身 |
|---|---|
| `skills/backend/examples/openapi-order-list.json` | API の契約（OpenAPI 3.1 の形で書いた、要求と応答の約束） |
| `samples/api/server.py` | 立てる入口。待ち受けの番号と注文の件数を受け取る |
| `samples/api/orders_api.py` | API の本体。一覧・詳細・出荷指示・取り消しを返す |
| `samples/api/test_orders_api.py` | 試験。契約・認可・冪等・エラー・ログを確かめる |
| `samples/api/seed-orders.json` | 見本の注文のデータ |
| `samples/api/db-access.json` | API がデータベースの表ごとに持つ操作の一覧 |

## 困ったとき

試験が落ちたときは、落ちた試験の名前と出力をそのまま My-Lab の Issue に貼ってください。よくあるつまずきは 2 つで、どちらも打ち直しで直ります。

- 「Address already in use」が出たら、ほかの物が 8080 番を使っています。番号を変えて立て直してください。
- 一覧を読んで 401 のままなら、鍵の前の Bearer と空白を確かめてください。

## 持ち主

見本の API は、バックエンドのスキル（`skills/backend/SKILL.md`）が持っています。契約を変えるときは、そのスキルの手順で契約から先に直します。
