# 暗号の使い方の決まり

> **3 行でわかる要約**
> 1. 暗号を使うコードと設計書が守る 11 の決まりを、出どころつきで並べた資料です。守りの側の決まりだけを持ちます。
> 2. 前の 9 つは `scripts/crypto-check.sh` がコードの足した行から落とし、残りの 2 つは設計書の暗号の表で確かめます。
> 3. パスワードの保存の決まりは security のスキルが持ち、この資料はそこを指すだけです。

## 用語

この資料に出る略語をまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 認証つき暗号（AEAD） | 暗号化と改ざんの検出を一度に行う方式。AES-GCM や ChaCha20-Poly1305 |
| nonce | 同じ鍵で 1 回だけ使う値。IV（暗号化の初期値）も同じ扱いにする |
| ECB | 塊ごとに独立して暗号化する利用モード。同じ塊が同じ暗号文になる |
| MAC | 共通の鍵で作る、改ざんの検出の印。HMAC はハッシュで作る MAC |
| 定数時間の比較 | 一致した字の数で時間が変わらない比べ方 |
| JWT | 署名つきの小さな JSON の札。alg の欄に署名の方式が入る |
| gitleaks | リポジトリの中の秘密の文字列（鍵やトークンの値）を探す道具 |
| OAEP、PSS | RSA の暗号化と署名に乱数を混ぜる、安全な詰め方 |
| PKCS#1 v1.5 | RSA の古い詰め方。暗号化に使うと、復号の失敗の違いから中身を推し量られる |
| KMS | 鍵を預かる管理の仕組み。鍵の本体は外に出さない |

## 11 の決まり

決まりは 11 個で、1 行に決まりと出どころを書きます。本に数値の無い決まりは「社内の決め」と書きます。

| # | 決まり | 出どころ | 確かめる所 |
|---|---|---|---|
| 1 | 暗号を自分で組まない。標準のライブラリの高い水準の API を使う | 暗号技術のすべて（実装の章）、OWASP Cryptographic Storage Cheat Sheet | レビュー |
| 2 | 共通鍵の暗号は認証つき暗号にする。ECB を使わず、CBC は MAC と組むときだけにする | 暗号技術のすべて（ブロック暗号の利用モードの章） | crypto-check の [モード] |
| 3 | nonce は鍵ごとに 1 回だけ使い、コードに直に書かない | 同上、NIST SP 800-38D | crypto-check の [nonce] |
| 4 | MD5 と SHA-1 を、改ざんの検出と署名に使わない | 暗号技術のすべて（ハッシュ関数の章） | crypto-check の [ハッシュ] |
| 5 | 鍵とトークンの乱数は、暗号用の乱数（secrets、crypto.randomBytes、getRandomValues）で作る | 同（乱数の章） | crypto-check の [乱数] |
| 6 | MAC と署名の比較は定数時間の関数（compare_digest、timingSafeEqual）で行う | 同（MAC の章） | crypto-check の [比較] |
| 7 | 証明書の検証を切らない（verify=False、rejectUnauthorized: false など） | 同（TLS の章） | crypto-check の [証明書] |
| 8 | JWT は受け付ける alg を固定し、none を受けない | RFC 8725（JWT の良い使い方） | crypto-check の [JWT] |
| 9 | 公開鍵は RSA なら 3072 ビット以上と OAEP か PSS、新しく作るなら Ed25519 か X25519 | 暗号技術のすべて（公開鍵暗号の章）、NIST SP 800-57 | crypto-check の [RSA] |
| 10 | 鍵はコードと設定のファイルに書かない。エンベロープ暗号で包み、入れ替えの周期を書く | 同（鍵の管理の章）、AWS KMS の文書 | 暗号の表。秘密の文字列は gitleaks |
| 11 | 設計書に暗号の表（守る物・方式・鍵の置き場・入れ替え・漏れたときの作り直し）を置く | 社内の決め（infra の秘密の置き場の表に合わせる） | `crypto-check.sh --table` |

パスワードの保存の決まり（Argon2id など）は `skills/security/references/auth-and-session.md` にあり、ここには書きません。

## 2 つの検査の分け方

auth-check と crypto-check は、見る物が違います。同じ決まりを 2 か所で決めないために、受け持ちを次の表で分けます。

| 検査 | 見る物 | パスワードについて落とす物 |
|---|---|---|
| `skills/security/scripts/auth-check.sh` | 認証とセッションの設計書 | 表に無い保存の方式、下限を下回る設定 |
| `skills/crypto/scripts/crypto-check.sh` | コードの足した行 | MD5・SHA-1・SHA-256 などの速いハッシュにパスワードを渡すコード |

設計書の数値が正しくても、コードが速いハッシュを呼べば守れません。そこで、コードの側の誤りだけを crypto-check が受け持ちます。

## crypto-check が落とす物

FAIL の行の角括弧には、次の表の決まりの名前が出ます。WARN は終了コードに数えず、理由を書けば残してよい印です。

| 決まり | 落とす物 | 言語 |
|---|---|---|
| ハッシュ | MD5 と SHA-1 の呼び出し。hashlib、createHash、createHmac、openssl dgst | Python、JS、TS、シェル |
| パスワード | パスワードの語を含む行で、速いハッシュを呼ぶ。openssl passwd | Python、JS、TS、シェル |
| モード | ECB。CBC は WARN | Python、JS、TS、シェル |
| nonce | nonce と IV の直書き。0 で埋めた値、文字列、固定の配列 | Python、JS、TS、シェル |
| 乱数 | 鍵・トークン・セッションの語の近くの Math.random と random。Math.random().toString(36) | Python、JS、TS |
| 比較 | 署名・MAC・digest を == で比べる行 | Python、JS、TS |
| 証明書 | verify=False、CERT_NONE、rejectUnauthorized: false、NODE_TLS_REJECT_UNAUTHORIZED=0、curl -k | Python、JS、TS、シェル |
| JWT | algorithms を渡さない検証、none を含む algorithms、署名の検証の停止 | Python、JS、TS |
| RSA | 3072 ビット未満の鍵、PKCS#1 v1.5 の暗号化、OAEP の無い openssl rsautl と pkeyutl | Python、JS、TS、シェル |

見る範囲の既定は、main との分岐点から作業ツリーまでの差分の、足した行だけです。追っていない新しいファイルは、全部の行を足した行と見ます。古いコードを直させないためで、全体は `--all` のときだけ見ます。

## 暗号でない用途の注釈

キャッシュのキーやファイルの指紋のように、改ざんの検出に使わない MD5 もあります。その行か直前の行に、次の形の注釈を書けば通します。

| 言語 | 注釈の形 |
|---|---|
| Python、シェル | `# 暗号ではない: キャッシュのキーに使うだけ` |
| JavaScript、TypeScript | `// 暗号ではない: 画像のファイル名を揃えるだけ` |

注釈で通るのは [ハッシュ] と [乱数] の 2 つだけです。理由の無い注釈（コロンのあとが空）は通しません。Python の `usedforsecurity=False` も、暗号でない用途の印として通します。注釈があっても、パスワード・証明書・比較・JWT・nonce・モード・RSA の 7 つは落とします。

## 出典

決まりの根拠にした資料で、参照日はどれも 2026-12-04 です。

| 資料 | 使った所 |
|---|---|
| IPUSIRON『暗号技術のすべて』（翔泳社） | 決まり 1〜7、9、10 |
| NIST SP 800-38D（<https://csrc.nist.gov/pubs/sp/800/38/d/final>） | nonce を鍵ごとに 1 回だけ使う |
| RFC 8725（<https://www.rfc-editor.org/rfc/rfc8725>） | JWT の alg の固定と none の拒否 |
| NIST SP 800-57 Part 1（<https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final>） | 鍵の長さと入れ替えの周期 |
| RFC 8017（<https://www.rfc-editor.org/rfc/rfc8017>） | OAEP と PSS |
| OWASP Cryptographic Storage Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html>） | 自分で組まない、鍵の置き場 |
| AWS KMS の文書（<https://docs.aws.amazon.com/kms/latest/developerguide/concepts.html>） | エンベロープ暗号と鍵の入れ替え |
