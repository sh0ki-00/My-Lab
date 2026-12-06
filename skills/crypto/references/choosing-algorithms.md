# 方式の選び方

> **3 行でわかる要約**
> 1. 守りたい性質から暗号の方式を選ぶための表です。用途ごとに、選ぶ方式と使わない方式と、使うライブラリの関数を並べます。
> 2. 迷ったときの既定は、共通鍵の AES-256-GCM と署名の Ed25519 です。TLS の鍵交換は X25519MLKEM768 を先頭に置きます。
> 3. 選んだ方式は、設計書の暗号の表の「方式」の列に、ライブラリの名前と一緒に書きます。

## 用語

この表に出る略語をまとめます。

| 用語 | 意味 |
|---|---|
| 機密性 | 他人に読ませないこと。暗号化が守る |
| 完全性 | 書き換えを見抜けること。MAC と署名が守る |
| 否認防止 | あとで「送っていない」と言わせないこと。署名だけが守る |
| HKDF | 1 つの秘密から、用途ごとの鍵を導く手順 |
| CSPRNG | 暗号用の、予測できない乱数の作り手。OS の乱数を種にする |
| ML-KEM、ML-DSA | 量子計算機でも破れない鍵の受け渡し（FIPS 203）と署名（FIPS 204） |
| X25519MLKEM768 | TLS 1.3 で X25519 と ML-KEM-768 を組む、ハイブリッドの鍵交換 |

## 守りたい性質から部品を選ぶ

暗号化は機密性だけを守り、改ざんは止めないので、守りたい性質を先に決め、そのあと次の図で部品を選びます。

```mermaid
flowchart TD
  Q["守りたい性質"] --> C["読ませない"]
  Q --> I["書き換えを見抜く"]
  Q --> N["本人の印を第三者に示す"]
  C --> AE["認証つき暗号 AES-GCM"]
  I --> MAC["HMAC-SHA256"]
  N --> SIG["署名 Ed25519"]
  AE --> K["鍵と nonce は CSPRNG で作る"]
  MAC --> K
  SIG --> K
```

図の読み方: 上の性質から下の部品へたどります。部品が違っても、鍵と nonce を暗号用の乱数で作る点はどれも同じです。

## 用途ごとの方式

用途ごとに、選ぶ方式・使わない方式・関数の例を並べます。使わない方式は、crypto-check が落とすか、レビューで止めます。

| 用途 | 選ぶ方式 | 使わない方式 | Python の例 | JavaScript と TypeScript の例 |
|---|---|---|---|---|
| データの暗号化 | AES-256-GCM、ChaCha20-Poly1305 | ECB、MAC の無い CBC、DES、RC4、自作の XOR | `AESGCM` | `createCipheriv("aes-256-gcm", ...)` |
| 改ざんの検出 | HMAC-SHA256 | MD5、SHA-1、鍵の無いハッシュ | `hmac.new(key, body, hashlib.sha256)` | `createHmac("sha256", key)` |
| 署名 | Ed25519、RSA-PSS（3072 ビット以上）。2030 年までに ML-DSA-65 か SLH-DSA へ移す | RSA の 2048 ビット以下、PKCS#1 v1.5 の暗号化 | `Ed25519PrivateKey` | `sign(null, data, privateKey)` |
| 鍵の交換 | X25519 のあと HKDF。2030 年までに ML-KEM-768 へ移す | 共有した秘密をそのまま鍵にする、Kyber の名前の方式 | `X25519PrivateKey`、`HKDF` | `diffieHellman`、`hkdfSync` |
| 公開鍵での暗号化 | RSA-OAEP（3072 ビット以上）か、X25519 と AEAD の組 | PKCS#1 v1.5 | `padding.OAEP` | `publicEncrypt` の OAEP |
| トークンと鍵の乱数 | CSPRNG で 32 バイト | `random`、`Math.random`、時刻を種にした乱数 | `secrets.token_urlsafe(32)` | `randomBytes(32)`、`getRandomValues` |
| JWT の署名 | EdDSA か RS256、受ける alg を 1 つに固定 | none、alg を固定しない検証 | `jwt.decode(..., algorithms=[...])` | `jwt.verify(..., { algorithms: [...] })` |
| 通信 | TLS 1.3（1.2 まで）、鍵交換の群の先頭に X25519MLKEM768、証明書の検証は既定のまま | 検証の停止、TLS 1.1 以下、X25519Kyber768Draft00 | `requests.get(url)` | `https.request(url)` |
| ファイルの指紋 | SHA-256 | MD5 と SHA-1（暗号でない用途は注釈で残せる） | `hashlib.sha256` | `createHash("sha256")` |

パスワードの保存は、決まりの持ち主が `skills/security/references/auth-and-session.md` なので、この表に入れません。

耐量子の関数名はライブラリの版で変わるので、表に書かず、入れるときにその版の文書で確かめます。期限と移す先の全体は、`references/crypto-rules.md` の決まり 9 の注にあります。

## 長さと数値

数値は本と NIST の文書から取り、どの文書から取ったかを出どころの列に書きます。

| 項目 | 値 | 出どころ |
|---|---|---|
| AES の鍵 | 256 ビット（128 ビットも可） | FIPS 197、暗号技術のすべて（共通鍵暗号の章） |
| AES-GCM の nonce | 12 バイトを、鍵ごとに 1 回だけ | NIST SP 800-38D |
| RSA の鍵 | 3072 ビット以上 | NIST SP 800-57 Part 1 |
| トークンの乱数 | 32 バイト | 社内の決め（セッションの ID の 64 ビットより長くとる） |
| HMAC の鍵 | 32 バイト以上 | RFC 2104（ハッシュの出力の長さ以上） |
| ML-KEM の既定 | ML-KEM-768（強さの段 3） | NIST IR 8547 の表 5 |
| 量子のあとも今のままでよい共通鍵とハッシュ | 128 ビット以上の強さ | NIST IR 8547 の 4.1.3 節 |

## 出典

参照日はどれも 2026-12-04 です。

| 資料 | 使った所 |
|---|---|
| IPUSIRON『暗号技術のすべて』（翔泳社） | 部品と守る性質の対応、利用モードの選び方 |
| FIPS 197（<https://csrc.nist.gov/pubs/fips/197/final>） | AES の鍵の長さ |
| NIST SP 800-38D（<https://csrc.nist.gov/pubs/sp/800/38/d/final>） | GCM の nonce |
| NIST SP 800-57 Part 1（<https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final>） | RSA の鍵の長さ |
| RFC 2104（<https://www.rfc-editor.org/rfc/rfc2104>） | HMAC の鍵の長さ |
| RFC 7748 と RFC 5869（<https://www.rfc-editor.org/rfc/rfc7748>、<https://www.rfc-editor.org/rfc/rfc5869>） | X25519 と HKDF |
| RFC 8725（<https://www.rfc-editor.org/rfc/rfc8725>） | JWT の alg |
| NIST IR 8547（<https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf>、参照日 2026-12-07） | 移す先と期限、ML-KEM-768 の既定、共通鍵の扱い |
| RFC 10024（<https://datatracker.ietf.org/doc/draft-ietf-tls-ecdhe-mlkem/>） | TLS の X25519MLKEM768 |
