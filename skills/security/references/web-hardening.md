# Web の守りの設定の決まり

> **3 行でわかる要約**
> 1. Web の応答に付ける守りの設定を、10 の決まりにした参考資料です。出どころは OWASP（Web の安全の非営利団体）の文書と MDN です。
> 2. 検査の web-hardening-check は、コードの差分と、保存した応答のヘッダーの 2 つを読みます。どちらも宛先には何も送りません。
> 3. Cookie と CORS は、設計書と契約を見る今の検査と分担し、ここではコードと応答の実物を見ます。

## 1. 目的と、今の決まりとの分け方

この資料は、作ったアプリの応答と、それを返すコードが、ブラウザの守りを正しく使っているかを確かめるために読みます。読むのは、バックエンドとフロントエンドの実装者と、実装の終わりにレビューするセキュリティの役です。

同じ題を見る決まりが、すでに 2 つあります。この資料の受け持ちは、設計で決めた事が実装と応答に落ちたかを見ることです。

| 題 | 設計と契約で決める所 | この資料で見る所 |
|---|---|---|
| Cookie の属性 | `auth-and-session.md` のセッションの決まり（auth-check が設計書を見る） | コードの Cookie を付ける呼び出しと、応答の Set-Cookie |
| CORS | backend の `contract-and-errors.md` の決まり 13（contract-check が契約の `x-cors` を見る） | コードの CORS の設定と、応答のヘッダー |
| 応答の保存 | backend の `authz-and-exfil.md` の「公開設定」の出口（Cache-Control: no-store） | 見ない |

図の読み方: 左の列が既にある決まりの置き場で、右の列がこの資料の検査です。設計書と契約が通っても、コードで属性を書き忘れれば、応答には出ません。

## 2. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| ヘッダー | 応答の本文の前に付く「名前: 値」の行。ブラウザへの指示もここで送る |
| HSTS | Strict-Transport-Security のヘッダー。決めた秒数のあいだ、ブラウザに HTTPS だけで来させる |
| CSP | Content-Security-Policy のヘッダー。ページが読み込んでよいスクリプトや画像の出どころを決める |
| nonce | 要求ごとに作る使い捨ての乱数。CSP とスクリプトの両方に書き、合う物だけを動かす |
| Cookie | サーバーがブラウザに預ける小さな値。セッションの ID を入れることが多い |
| origin | スキーム・ホスト・ポートの組。`https://shop.example.invalid` のように書く |
| CORS | 別の origin のページから、ブラウザが API を呼ぶための許可の仕組み（Cross-Origin Resource Sharing） |
| 資格情報 | Cookie や認証のヘッダーのように、呼び手が誰かを示す値 |
| SSRF | サーバーに、内側の宛先への要求を出させる手口（Server-Side Request Forgery） |
| 許す宛先の一覧 | 取りに行ってよいホストを並べた一覧。一覧に無いホストへは送らない |

## 3. 10 の決まり

決まりは 10 個で、調査報告書の 11-6 節の H が元です。「OWASP Top 10」の列は、2025 年版の分類の番号を示します。「検査」の列は、コードと保存したヘッダーのどちらで落とすかを示します。

| # | 決まり | 出どころ | OWASP Top 10 | 検査 |
|---|---|---|---|---|
| 1 | HSTS を付ける。max-age は 2 年（63072000 秒）を推し、1 年（31536000 秒）を下限にする。includeSubDomains を付ける | OWASP の HTTP Headers Cheat Sheet、MDN | A02 | ヘッダーの [HSTS]、コードの [ヘッダー] |
| 2 | CSP を付け、script-src に 'unsafe-inline' を書かない。nonce か hash と 'strict-dynamic' で許し、object-src と base-uri を閉じる | OWASP の Content Security Policy Cheat Sheet | A05 | 両方の [CSP] |
| 3 | X-Content-Type-Options: nosniff を付ける | OWASP の HTTP Headers Cheat Sheet | A02 | ヘッダーの [nosniff]、コードの [ヘッダー] |
| 4 | Referrer-Policy を明示する。推す値は strict-origin-when-cross-origin | 同上 | A02 | ヘッダーの [Referrer-Policy] |
| 5 | ほかのサイトの枠に入れさせない。CSP の frame-ancestors を 'none' か 'self' にし、古いブラウザ向けに X-Frame-Options: DENY も付ける | OWASP の HTTP Headers Cheat Sheet と CSP の Cheat Sheet | A02 | ヘッダーの [フレーム]、コードの [ヘッダー] |
| 6 | Cookie には Secure・HttpOnly・SameSite（Strict か Lax）を明示する。ブラウザの既定に頼らない | OWASP の Session Management Cheat Sheet | A02 | 両方の [Cookie] |
| 7 | 資格情報を許す CORS では、origin を一覧で書く。`*` と、受けた origin のそのままの返しを使わない | MDN の CORS、FastAPI の文書 | A01 | 両方の [CORS] |
| 8 | 利用者の入力から作った URL を取りに行くときは、許す宛先の一覧と照らし、スキームとポートは自分で決め、転送を追わない | OWASP の SSRF Prevention Cheat Sheet | A01 | コードの [SSRF]（WARN） |
| 9 | 受け取るファイルは、許す種類の一覧と大きさの上限で確かめる。大きさは、本文を読む前に Content-Length で断る。Content-Type を信じず、名前はアプリで作り直し、公開の置き場の外に置く | OWASP の File Upload Cheat Sheet | A06 | コードの [アップロード]（WARN） |
| 10 | 守りのヘッダーを切らない。X-Powered-By を消し、Server に版を出さない | OWASP の HTTP Headers Cheat Sheet、Top 10 の A02 | A02 | コードの [ヘッダー]、ヘッダーの [情報の漏れ]（WARN） |

A01 は Broken Access Control で、A02 は Security Misconfiguration です。A05 は Injection、A06 は Insecure Design を指します。2025 年版では、SSRF（CWE-918）と CORS の設定の誤りが A01 に入りました。A02 には、Cookie の属性の欠け（CWE-614、CWE-1004）が入っています。

決まり 8 と 9 を WARN に留めた理由は、静的な検査では確かめ方の全部を追えないからです。この検査は、宛先の照らし合わせを別の関数に分けた書き方を読みきれません。受け取りの確かめを別のファイルに置いた書き方も同じです。

## 4. 推すヘッダーの全文

推すヘッダーの全文です。`curl -sI` の出力と同じ形で、同じ中身が雛形の `../templates/web-hardening/recommended-headers.txt` にもあります。2 か所の一致は、検査の自己試験が確かめます。

```text
HTTP/2 200
content-type: text/html; charset=utf-8
strict-transport-security: max-age=63072000; includeSubDomains
content-security-policy: default-src 'self'; script-src 'nonce-<要求ごとに作る値>' 'strict-dynamic'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'
x-content-type-options: nosniff
x-frame-options: DENY
referrer-policy: strict-origin-when-cross-origin
permissions-policy: geolocation=(), camera=(), microphone=()
cross-origin-opener-policy: same-origin
set-cookie: __Host-sid=<セッションの ID>; Path=/; Secure; HttpOnly; SameSite=Strict
```

値ごとの理由は、次の表のとおりです。

| ヘッダー | 値の理由 | 出どころ |
|---|---|---|
| strict-transport-security | 2 年は OWASP の推す値。preload の一覧に載せるには 1 年以上と includeSubDomains が要る。preload は申し込みが要るので、雛形には書かない | OWASP の HTTP Headers Cheat Sheet、MDN |
| content-security-policy | OWASP の厳しい方針の例に、default-src と frame-ancestors を足した形 | OWASP の CSP の Cheat Sheet |
| x-content-type-options | 有効な値は nosniff だけ | OWASP の HTTP Headers Cheat Sheet、Next.js の文書 |
| x-frame-options | frame-ancestors を読めない古いブラウザ向けの予備 | OWASP の HTTP Headers Cheat Sheet |
| referrer-policy | 別の origin には origin だけを送り、HTTP への遷移では何も送らない | 同上 |
| permissions-policy と cross-origin-opener-policy | 使わない機能を閉じ、別の窓と同じ処理の場を分ける。検査は見ない | 同上 |
| set-cookie | `__Host-` は、Secure・Path=/・Domain なしをブラウザに強いる名前の頭 | OWASP の Session Management Cheat Sheet |

JSON だけを返す API では、CSP を `default-src 'none'; frame-ancestors 'none'` にします。何も読み込まない応答に、スクリプトの許可は要らないからです。形は `../templates/web-hardening/fastapi_app.py` にあります。

Express・Next.js・FastAPI での付け方は、雛形のディレクトリ `../templates/web-hardening/` にあります。Express は `express.mjs`、Next.js は `next.config.mjs` と `next-proxy.ts` と `next-route.ts`、FastAPI は `fastapi_app.py` です。

## 5. コードの検査の決まり

コードの検査は、JavaScript・TypeScript・Python のファイルを、文字の並びで照らします。照らす前に、コメントと Python の docstring（関数やファイルの頭に置く説明）を空白に替えます。文字列は残すので、CSP の文字列や origin の `*` は見えます。

| 決まりの札 | 落とす書き方 | 落とさない書き方 | 重さ |
|---|---|---|---|
| [Cookie] | Express の `res.cookie`、Next.js の `cookies().set`、Python の `set_cookie`、手で書いた Set-Cookie、express-session の cookie で、3 つの属性のどれかが無いか、false か None | 名前で渡した設定（`const SESSION_COOKIE = {...}`）に 3 つがある。名前に csrf か xsrf を含む Cookie の HttpOnly | FAIL |
| [Cookie] | Django の `SESSION_COOKIE_SECURE = False` など、属性を切る設定 | 属性を True にした設定 | FAIL |
| [CORS] | cors の `origin: '*'` か `origin: true` と `credentials: true` の組。FastAPI の `allow_origins=["*"]` と `allow_credentials=True` の組。ヘッダーを手で書いた同じ組 | 資格情報を許さない `*`。一覧で書いた origin | FAIL |
| [ヘッダー] | helmet の守りを false にする設定、守りのヘッダーを消す呼び出し、Django の nosniff と HSTS を切る設定 | 理由の注釈のある行 | FAIL |
| [CSP] | script-src に 'unsafe-inline' があり、nonce も hash も無い文字列 | nonce か hash のある script-src（'unsafe-inline' はブラウザが無視する） | FAIL |
| [SSRF] | fetch・axios・got・requests・httpx・urlopen の最初の引数が、利用者の入力か、それを 1 段で入れた変数 | ファイルの中に、許す宛先の一覧の名前がある | WARN |
| [アップロード] | multer の limits.fileSize か fileFilter の欠け。FastAPI の UploadFile と Django の request.FILES と、Next.js の File で、大きさか種類の確かめの名前が無い | 大きさの上限の名前（MAX_UPLOAD_BYTES など）と、許す種類の一覧の名前がある | WARN |

利用者の入力と見なすのは、Express の `req.query`・`req.body`・`req.params` と、Next.js の `searchParams.get` と `request.nextUrl` です。Python では `request.args` などの要求の値に加え、FastAPI の関数の引数のうち、名前に url を含む物も数えます。許す宛先の一覧と見なす名前は、allow か allowed で始まります。終わりは host・list・origin・domain・url のどれかで、`ALLOWED_LOGO_HOSTS` も当たります。

CSP の検査は、コードでは script-src だけを見ます。default-src にだけ書いた 'unsafe-inline' は、保存したヘッダーの検査で見ます。同じ方針の中に script-src があるかを、コードの文字列からは決めきれないからです。

## 6. 保存したヘッダーの検査

`--headers <ファイル>` は、依頼者が開発環境から保存した応答のヘッダーを読みます。検査は URL を取りに行かず、ファイルを読むだけです。保存の宛先は、手元で起こしたアプリ（127.0.0.1・localhost・::1）だけにします。security のスキルの決まりと同じです。

保存は `curl -sI https://localhost:8443/orders > tmp/flow/<件名>/headers.txt` の形で、依頼者が行います。転送があって `-L` で追ったときは、検査は最後の応答を見ます。

| 決まりの札 | 落とす応答 | 重さ |
|---|---|---|
| [HSTS] | ヘッダーが無い。max-age が 31536000 秒より短い | FAIL |
| [HSTS] | includeSubDomains が無い | WARN |
| [CSP] | ヘッダーが無い（Report-Only だけも含む）。script-src も default-src も無い。どの方針もインラインのスクリプトを許す | FAIL |
| [nosniff] | X-Content-Type-Options が nosniff の 1 つでない | FAIL |
| [Referrer-Policy] | 無い。unsafe-url か no-referrer-when-downgrade | FAIL |
| [Referrer-Policy] | origin か origin-when-cross-origin（HTTP への遷移でも origin を送る） | WARN |
| [フレーム] | frame-ancestors が無く、X-Frame-Options も DENY か SAMEORIGIN でない。frame-ancestors が `*` | FAIL |
| [Cookie] | Set-Cookie に Secure・HttpOnly・SameSite（Strict か Lax）のどれかが無い。名前に csrf か xsrf を含む Cookie は、HttpOnly を求めず INFO の行を出す | FAIL |
| [CORS] | Access-Control-Allow-Origin が `*` で、Access-Control-Allow-Credentials が true | FAIL |
| [情報の漏れ] | X-Powered-By がある。Server に数字（版）がある。X-XSS-Protection が 1 で始まる | WARN |

手元のアプリが HTTP だけで動くときは、HSTS はブラウザが無視するので、保存した応答にも出ません。そのときは `--http-only <理由>` を付けます。検査は HSTS を見ずに、理由を INFO の行に出します。理由の無い `--http-only` は、使い方の誤り（終了コード 2）です。本番と同じ HTTPS の応答で、HSTS を確かめ直してください。

CSRF（別のサイトから利用者になりすまして書き込ませる手口）を防ぐトークンには、画面のスクリプトが Cookie から読む作りがあります。この作りを許すために、名前に csrf か xsrf を含む Cookie には HttpOnly を求めません。これは社内の決めです。

## 7. 許す注釈の形

許す注釈は `web-hardening-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。理由の無い注釈は効きません。

| 許せる決まり | 例 |
|---|---|
| [Cookie] | 別のサイトの枠に埋める部品で、SameSite=None が要る |
| [ヘッダー] | 前段の配信の層で、同じヘッダーを付けている |
| [SSRF] | 宛先の照らし合わせを、呼ぶ前の別の関数で済ませている |
| [アップロード] | 種類と大きさを、前段の配信の層で確かめている |

[CORS] と [CSP] には、許す注釈がありません。資格情報と `*` の組はブラウザが応答を捨てるので、動く理由がありません。受けた origin をそのまま返す書き方と 'unsafe-inline' は、守りを外すことと同じです。どちらも書き方を直します。

## 8. 範囲と道具

範囲は 2 つで、古いコードで検査が数百件鳴るのを避けるために、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

複数の行にまたがる呼び出しは、どれか 1 行が差分にあれば見ます。設定の中身を名前で渡した呼び出しは、同じファイルの定義を足して読みます。見ない場所は、対象から見た道筋に `fixtures` を含むファイルです。`node_modules`・`.venv`・`build`・`dist`・`.next` の下も見ません。

外の道具は使いません。標準のライブラリだけで照らすので、道具が無いことの INFO の行も出ません。道具を足す案は見送りました。semgrep（規則で書いたコードの照合の道具）は手元に無く、入れる承認もありません。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行です。最後は `RESULT: PASS|FAIL web-hardening-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行で終わります。

## 9. やらないこと

この検査は守りの側の物で、攻撃のコードと、穴を突く手順は書きません。負例は、静かな設定とコードの文字だけにします。動いているアプリへの要求は送らず、応答は依頼者が保存したファイルだけを読みます。

## 10. 確かめた物と、確かめていない物

確かめた物は、2026-12-06 に下の出典の文書で読んだ値です。HSTS の 63072000 秒と、下限の 31536000 秒が当たります。CSP の厳しい方針の例と、Cookie の 3 つの属性と `__Host-` の条件も当たります。資格情報と `*` の組をブラウザが捨てること、Top 10:2025 の分類と CWE の振り分けも、同じ日に確かめました。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| helmet の古い設定名（hsts、frameguard、noSniff）が今も効くか | helmet の文書は新しい名前（strictTransportSecurity など）だけを載せている | helmet を入れて、古い名前で false を渡した応答を見る |
| helmet の `xFrameOptions: { action: 'deny' }` の形 | 文書の該当の節を開いていない | helmet の文書の X-Frame-Options の節を読む |
| Next.js の `poweredByHeader: false` | Next.js の文書のその節を開いていない | Next.js の文書の poweredByHeader の節を読む |
| 雛形と完成例のコードが、部品を入れて動くか | express・helmet・cors・multer・next・fastapi が手元に無い | 部品を入れたプロジェクトで、応答を `curl -sI` で保存し `--headers` に掛ける |
| 完成例の保存したヘッダー | 完成例のアプリを起こしていない。雛形の値から作った架空の応答 | 上と同じ |

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

| 資料 | 使った所 |
|---|---|
| OWASP Top 10:2025（<https://top10.owasp.org/2025/>） | 分類の番号。A01 の SSRF と CORS、A02 のヘッダーと Cookie の CWE、A06 の CWE-434 |
| OWASP HTTP Headers Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html>） | HSTS・nosniff・X-Frame-Options・Referrer-Policy・X-Powered-By・Server・X-XSS-Protection の値 |
| OWASP Content Security Policy Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html>） | nonce と hash、'strict-dynamic'、frame-ancestors、厳しい方針の例 |
| OWASP Session Management Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html>） | Cookie の 3 つの属性、Domain と Path、`__Host-` |
| OWASP Server-Side Request Forgery Prevention Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html>） | 許す宛先の一覧、要求を自分で組む、転送を追わない |
| OWASP File Upload Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html>） | 拡張子の一覧、Content-Type を信じない、大きさの上限、名前の作り直し、置き場 |
| MDN「Strict-Transport-Security」（<https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security>） | max-age の単位、preload の下限、HTTP では無視されること |
| MDN「Cross-Origin Resource Sharing (CORS)」（<https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS>） | 資格情報つきの要求に `*` を返せないこと |
| Next.js の文書「Content Security Policy」と「headers」（<https://nextjs.org/docs/app/guides/content-security-policy>） | proxy.ts での nonce、next.config.js の headers の形 |
| helmet の文書（<https://helmet.js.org/>） | 設定の名前、関数で渡す nonce、既定のヘッダー |
| FastAPI の文書「CORS」（<https://fastapi.tiangolo.com/tutorial/cors/>） | allow_credentials と `["*"]` の組を使えないこと |
