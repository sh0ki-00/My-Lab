# 完成例: 注文一覧の API に、Web の守りの設定を当てる

> **3 行でわかる要約**
> 1. 注文一覧の API（Express）に、Web の守りの 10 の決まりを当てた完成例です。数値と宛先は架空です。
> 2. コードの `orders-app.mjs` は `--all` で、保存したヘッダーの `headers-dev.txt` は `--headers` で、どちらも FAIL 0・WARN 0 です。
> 3. 部品を入れて動かしてはいないので、保存したヘッダーは雛形の値から作った架空の応答です。

## 1. ファイルと決まりの対応

完成例は、Express のアプリ 1 本と、その応答のヘッダーを保存したファイル 1 本です。どのファイルの、どの所が、どの決まりの見本かを表にしました。決まりの番号は `../../references/web-hardening.md` の 3 節と同じです。

| ファイル | 所 | 見本の決まり |
|---|---|---|
| `orders-app.mjs` | helmet の設定。nonce を要求ごとに作り、HSTS と枠の禁止と Referrer-Policy を明示する | 1、2、3、4、5 |
| `orders-app.mjs` | `app.disable('x-powered-by')` | 10 |
| `orders-app.mjs` | セッションの Cookie。`__Host-` を付け、3 つの属性を名前の付いた設定で渡す | 6 |
| `orders-app.mjs` | `/api` の CORS。店の画面の origin を一覧で書き、資格情報を許す | 7 |
| `orders-app.mjs` | 店のロゴの取り込み。https と許すホストの一覧で照らし、転送を追わない | 8 |
| `orders-app.mjs` | 領収書の受け取り。大きさの上限、種類の一覧、先頭のバイト、名前の作り直し | 9 |
| `headers-dev.txt` | 上のアプリが返すはずの応答。手元の宛先（localhost）から保存した形 | 1〜7、10 |

宛先の `example.invalid` は、どこにも届かない例の名前です。領収書の上限の 2MB と、取り込みの打ち切りの 3 秒も架空の値です。

## 2. 直す前と直したあと

直す前のアプリは、4 つの書き方で検査に落ちていました。下の表は、直す前の行と、検査の出した札と、直した形の対応です。

| 直す前の書き方 | 検査の札 | 直した形 |
|---|---|---|
| `res.cookie('sid', id)` | [Cookie] の FAIL | `res.cookie('__Host-sid', id, SESSION_COOKIE)` |
| `cors({ origin: true, credentials: true })` | [CORS] の FAIL | `cors({ origin: SHOP_ORIGINS, credentials: true })` |
| `fetch(req.body.logoUrl)` | [SSRF] の WARN | URL を組み、`ALLOWED_LOGO_HOSTS` と照らしてから取る |
| `multer({ dest: 'uploads/' })` | [アップロード] の WARN | `RECEIPT_UPLOAD` で大きさと種類を決め、先頭のバイトも確かめる |

直す前の形は、同じ決まりの負例として `../../evals/fixtures/web-hardening/cases/` にもあります。負例は設定とコードの文字だけで、動かす物ではありません。

ロゴの取り込みでは、許すホストの一覧の名前を `ALLOWED_LOGO_HOSTS` にしました。検査は、allow か allowed で始まり host で終わる名前を、一覧があると見なします。名前が `SHOP_HOSTS` のままだと、照らし合わせを書いていても WARN が残ります。

## 3. 検査の結果

完成例の置き場を、2 つの使い方で見た出力は次のとおりです。2026-12-06 にこの作業ツリーで回しました。

```text
$ bash skills/security/scripts/web-hardening-check.sh --all skills/security/examples/web-hardening
RESULT: PASS web-hardening-check (FAIL 0、WARN 0、見た行 79、ファイル 1、範囲 全体)
$ bash skills/security/scripts/web-hardening-check.sh --headers skills/security/examples/web-hardening/headers-dev.txt
RESULT: PASS web-hardening-check (FAIL 0、WARN 0、見た行 16、ファイル 1、範囲 ヘッダー headers-dev.txt)
```

確かめていないことが 2 つあります。1 つは、アプリが部品を入れて動くかです。もう 1 つは、helmet が本当にこのヘッダーを返すかです。express・helmet・cors・multer が手元に無いので、どちらも回していません。部品を入れたプロジェクトでは、応答を `curl -sI` で保存し、`--headers` に掛けて確かめ直します。
