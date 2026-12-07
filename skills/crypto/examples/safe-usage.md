# 完成例: 暗号の安全な使い方のコード片

> **3 行でわかる要約**
> 1. 暗号を使う所で写してよい書き方の完成例です。Python・TypeScript・シェル・C#・nginx・Go で並べました。
> 2. どのコード片も、標準のライブラリの高い水準の API だけを使い、`scripts/crypto-check.sh` を通ります。
> 3. 鍵は KMS（鍵を預かる管理の仕組み）か秘密の置き場から読む前提で、コードに鍵の値は書いていません。

| 項目 | 内容 |
|---|---|
| 読み手 | 暗号を使うコードを書くバックエンドの役割と、PR をレビューする人 |
| 使い方 | 用途の節を探し、関数の形を写す。鍵の読み方は各プロジェクトの秘密の置き場に合わせる |
| 確かめ方 | `bash skills/crypto/scripts/crypto-check.sh --selftest` が、この文書のコード片を全部検査する |

## 用語

この文書に出る略語を、先にまとめます。

| 用語 | 意味 |
|---|---|
| AEAD | 認証つき暗号。暗号化と改ざんの検出を一度に行う。AES-GCM など |
| nonce | 同じ鍵で 1 回だけ使う値。AES-GCM では 12 バイト |
| HMAC | 共通の鍵とハッシュで作る、改ざんの検出の印 |
| 定数時間の比較 | 一致した字の数で時間が変わらない比べ方。署名の当て推量を防ぐ |
| JWT | 署名つきの小さな JSON の札。alg の欄に署名の方式が入る |
| 鍵交換の群 | TLS の鍵交換で使う方式の並び。先頭ほど優先する |
| X25519MLKEM768 | X25519 と ML-KEM-768（量子計算機でも破れない鍵の受け渡し）を組んだ、ハイブリッドの群 |

## データを暗号化する（Python）

AES-GCM で暗号化し、nonce は暗号化のたびに作って暗号文の頭に付けます。鍵には、KMS から取り出したデータ鍵を毎回渡します。

```python
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def seal(data_key: bytes, plain: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(data_key).encrypt(nonce, plain, aad)


def open_sealed(data_key: bytes, sealed: bytes, aad: bytes) -> bytes:
    nonce, body = sealed[:12], sealed[12:]
    return AESGCM(data_key).decrypt(nonce, body, aad)
```

aad（暗号化しないが改ざんは見つけたい付け足しの値）には、行の ID のような持ち主の印を入れます。こうしておくと、別の行の暗号文に差し替えられたときに復号が失敗します。

## トークンを作り、署名を比べる（Python）

トークンは `secrets` で作り、HMAC の比較は `hmac.compare_digest` で行います。`==` で比べると、先頭から一致した字の数が応答の時間に出てしまいます。

```python
import hashlib
import hmac
import secrets


def new_reset_token() -> str:
    return secrets.token_urlsafe(32)


def verify_webhook(secret: bytes, body: bytes, received: str) -> bool:
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received)
```

## 外へつなぎ、JWT を確かめる（Python）

証明書の検証は既定のまま残し、宛先が社内の CA（証明書の発行元）の証明書なら、その束のパスを渡します。JWT は受け付ける alg を 1 つに固定します。

```python
import jwt
import requests


def fetch_status(url: str, ca_bundle: str) -> dict:
    resp = requests.get(url, verify=ca_bundle, timeout=5)
    resp.raise_for_status()
    return resp.json()


def read_claims(token: str, public_key: str) -> dict:
    return jwt.decode(token, public_key, algorithms=["EdDSA"], audience="orders-api")
```

## 暗号化と比較とトークン（TypeScript）

Node.js の `node:crypto` だけで、前の節と同じ 3 つを書きました。認証の印（auth tag）は、nonce と一緒に暗号文の頭に持ちます。

```typescript
import { createCipheriv, createDecipheriv, randomBytes, timingSafeEqual, createHmac } from "node:crypto";

export function seal(dataKey: Buffer, plain: Buffer): Buffer {
  const nonce = randomBytes(12);
  const c = createCipheriv("aes-256-gcm", dataKey, nonce);
  const body = Buffer.concat([c.update(plain), c.final()]);
  return Buffer.concat([nonce, c.getAuthTag(), body]);
}

export function openSealed(dataKey: Buffer, sealed: Buffer): Buffer {
  const d = createDecipheriv("aes-256-gcm", dataKey, sealed.subarray(0, 12));
  d.setAuthTag(sealed.subarray(12, 28));
  return Buffer.concat([d.update(sealed.subarray(28)), d.final()]);
}

export function newResetToken(): string {
  return randomBytes(32).toString("base64url");
}

export function verifyWebhook(secret: Buffer, body: Buffer, received: string): boolean {
  const expected = createHmac("sha256", secret).update(body).digest();
  const got = Buffer.from(received, "hex");
  return got.length === expected.length && timingSafeEqual(got, expected);
}
```

長さを先に比べるのは、`timingSafeEqual` が長さの違う 2 つを受けないからです。長さは秘密ではないので、先に比べても署名の中身は漏れません。

## JWT の確かめ（TypeScript）

jsonwebtoken でも jose でも、受け付ける alg を渡します。渡さないと、トークンの頭に書かれた alg をそのまま信じてしまうからです。

```typescript
import jwt from "jsonwebtoken";

export function readClaims(token: string, publicKey: string) {
  return jwt.verify(token, publicKey, { algorithms: ["RS256"], audience: "orders-api" });
}
```

## 鍵と指紋をシェルで作る

新しい署名の鍵は Ed25519 で作り、RSA が要る相手には 3072 ビットで作ります。どちらも 2030 年のあとに非推奨なので、暗号の表の「量子への備え」に ML-DSA へ移す期限を書きます。配る物の指紋（ハッシュの値）は、SHA-256 で取って一緒に置きます。

```bash
openssl genpkey -algorithm ed25519 -out signing.key
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out legacy-partner.key
openssl dgst -sha256 release.tar.gz
openssl rand -hex 32
```

RSA の暗号化がどうしても要るときは、`openssl pkeyutl -encrypt -pkeyopt rsa_padding_mode:oaep` のように OAEP を付けます。

## 暗号化と比較とトークンと JWT（C#）

.NET の `System.Security.Cryptography` の型だけで書きます。nonce とトークンは `RandomNumberGenerator` で作り、`System.Random` は使いません。証明書の検証は `HttpClient` の既定のままにし、呼び戻しを書きません。

```csharp
using System.Security.Cryptography;
using Microsoft.IdentityModel.Tokens;

public static class SealedBox
{
    public static byte[] Seal(byte[] dataKey, byte[] plain)
    {
        var nonce = RandomNumberGenerator.GetBytes(AesGcm.NonceByteSizes.MaxSize);
        var tag = new byte[AesGcm.TagByteSizes.MaxSize];
        var sealedBytes = new byte[plain.Length];
        using var gcm = new AesGcm(dataKey, tag.Length);
        gcm.Encrypt(nonce, plain, sealedBytes, tag);
        return [.. nonce, .. tag, .. sealedBytes];
    }

    public static bool IsSignedBy(byte[] macKey, byte[] body, byte[] receivedMac) =>
        CryptographicOperations.FixedTimeEquals(HMACSHA256.HashData(macKey, body), receivedMac);

    public static string NewResetToken() => Convert.ToHexString(RandomNumberGenerator.GetBytes(32));

    public static TokenValidationParameters JwtRules(SecurityKey publicKey) => new()
    {
        ValidIssuer = "https://auth.example.invalid",
        ValidAudience = "orders-api",
        IssuerSigningKey = publicKey,
        ValidateIssuerSigningKey = true,
        ValidAlgorithms = [SecurityAlgorithms.RsaSha256],
    };
}
```

`ValidateLifetime` と `RequireSignedTokens` は既定の true のまま使い、`ValidateIssuerSigningKey` には true を書きます。既定が false だからです。RSA の暗号化が要るときは、`RSA.Create(3072)` と `RSAEncryptionPadding.OaepSHA256` で作ります。

## TLS の鍵交換を量子に備える（nginx・TypeScript・Go）

新しく作る通信は、鍵交換の群の先頭に X25519MLKEM768 を置きます。今集めて後で解く攻撃（通信を今録っておき、量子計算機ができてから解く攻撃）があるので、鍵の受け渡しは署名より先に移します。相手が ML-KEM を持たなくても、次の X25519 でつながります。

```nginx
ssl_protocols TLSv1.3 TLSv1.2;
ssl_ecdh_curve X25519MLKEM768:X25519:prime256v1;
```

```typescript
import { createSecureContext } from "node:tls";

export const tlsContext = createSecureContext({
  minVersion: "TLSv1.2",
  ecdhCurve: "X25519MLKEM768:X25519:P-256",
});
```

```go
cfg := &tls.Config{
	MinVersion:       tls.VersionTLS13,
	CurvePreferences: []tls.CurveID{tls.X25519MLKEM768, tls.X25519},
}
```

nginx と Node は、組み込んだ OpenSSL が X25519MLKEM768 を知らないと起動で失敗します。入れる前に、その版で群の名前が通るかを確かめます。Go は CurvePreferences を書かなければ、1.24 から既定で X25519MLKEM768 を使います。方式の並びはコードに散らさず、1 か所の設定から読みます（決まり 14）。
