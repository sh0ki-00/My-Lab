# sample-shop

sample-shop は、見本の店の注文を一覧で見るための小さな管理画面です。

## 動かし方

次の命令で、試験を回してからサーバーを立てます。

```sh
$ python3 -I api/test_api.py
$ python3 api/server.py --port <ポート>
```

- 期待結果: 試験の最後の行が OK になり、サーバーが待ち受けを始める。

## 置き場の地図

| 置き場 | 中身 |
|---|---|
| app/ | 画面の HTML と CSS |
| api/ | 注文の API |

## 困ったとき

動かないときは、Issue に手順と出たエラーを書いてください。
