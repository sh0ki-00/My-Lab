# 暗号の使い方の決まり

> **3 行でわかる要約**
> 1. 暗号を使うコードと設計書が守る 16 の決まりを、出どころつきで並べた資料です。守りの側の決まりだけを持ちます。
> 2. 12〜16 は量子への備えです。今の公開鍵の方式は 2030 年のあとに非推奨、2035 年のあとに禁止になります。
> 3. コードは `scripts/crypto-check.sh` が足した行から落とし、設計書は `--table` で暗号の表を見ます。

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
| 耐量子暗号 | 量子計算機でも破れないとされる公開鍵の方式。PQC とも書く |
| ML-KEM | 耐量子の鍵の受け渡しの方式（FIPS 203）。既定は ML-KEM-768 |
| ML-DSA、SLH-DSA | 耐量子の署名の方式（FIPS 204 と FIPS 205） |
| ハイブリッド | 今の方式と耐量子の方式を組み、どちらかが破られなければ守れる作り |
| X25519MLKEM768 | TLS 1.3 のハイブリッドの鍵交換の群。X25519 と ML-KEM-768 を組む |
| 鍵交換の群 | TLS の鍵交換で使う方式の並び。nginx の ssl_ecdh_curve や OpenSSL の Groups で書く |
| 今集めて後で解く攻撃 | 暗号文を今録っておき、量子計算機ができてから解く攻撃 |
| 守る年数 | 守る物が、何年のあいだ読まれてはいけないか |

## 16 の決まり

決まりは 16 個で、1 行に決まりと出どころを書きます。本に数値の無い決まりは「社内の決め」と書きます。

| # | 決まり | 出どころ | 確かめる所 |
|---|---|---|---|
| 1 | 暗号を自分で組まない。標準のライブラリの高い水準の API を使う | 暗号技術のすべて（実装の章）、OWASP Cryptographic Storage Cheat Sheet | レビュー |
| 2 | 共通鍵の暗号は認証つき暗号にする。ECB を使わず、CBC は MAC と組むときだけにする | 暗号技術のすべて（ブロック暗号の利用モードの章） | crypto-check の [モード] |
| 3 | nonce は鍵ごとに 1 回だけ使い、コードに直に書かない | 同上、NIST SP 800-38D | crypto-check の [nonce] |
| 4 | MD5 と SHA-1 を、改ざんの検出と署名に使わない | 暗号技術のすべて（ハッシュ関数の章） | crypto-check の [ハッシュ] |
| 5 | 鍵とトークンの乱数は、暗号用の乱数（secrets、crypto.randomBytes、getRandomValues、RandomNumberGenerator）で作る | 同（乱数の章） | crypto-check の [乱数] |
| 6 | MAC と署名の比較は定数時間の関数（compare_digest、timingSafeEqual、FixedTimeEquals）で行う | 同（MAC の章） | crypto-check の [比較] |
| 7 | 証明書の検証を切らない（verify=False、rejectUnauthorized: false など） | 同（TLS の章） | crypto-check の [証明書] |
| 8 | JWT は受け付ける alg を固定し、none を受けない | RFC 8725（JWT の良い使い方） | crypto-check の [JWT] |
| 9 | 公開鍵は RSA なら 3072 ビット以上と OAEP か PSS、今の方式で新しく作るなら Ed25519 か X25519。期限は下の注 | 暗号技術のすべて（公開鍵暗号の章）、NIST SP 800-57、NIST IR 8547 | crypto-check の [RSA] |
| 10 | 鍵はコードと設定のファイルに書かない。エンベロープ暗号で包み、入れ替えの周期を書く | 同（鍵の管理の章）、AWS KMS の文書 | 暗号の表。秘密の文字列は gitleaks |
| 11 | 設計書に暗号の表（守る物・方式・鍵の置き場・入れ替え・漏れたときの作り直し）を置く | 社内の決め（infra の秘密の置き場の表に合わせる） | `crypto-check.sh --table` |
| 12 | 暗号の表に「守る年数」と「量子への備え」の列を足す。公開鍵を使う行には、移す先と期限を書く | NIST IR 8547 の表 2〜5 | `crypto-check.sh --table`（列が無いと WARN、欄の欠けは FAIL） |
| 13 | 新しく作る通信の鍵交換は、ハイブリッドの X25519MLKEM768 を先頭に置く | RFC 10024、NIST IR 8547 の 4.1.2 節と 4.2 節 | crypto-check の [鍵交換]（WARN） |
| 14 | 方式と鍵の長さをコードに散らさず、1 か所の設定で差し替えられるようにする | NIST IR 8547 の 1.1 節 | レビュー（人の確認） |
| 15 | 守る年数が 10 年を超える行は、鍵の受け渡しを先に ML-KEM へ移す | NIST IR 8547 の 4.1.2 節（今集めて後で解く攻撃） | `crypto-check.sh --table` の [守る年数] |
| 16 | 耐量子の方式も自分で組まない。標準になる前の Kyber の名前の方式を使わない | 決まり 1、RFC 10024 | crypto-check の [古い方式] |

### 決まり 9 の期限の注

NIST IR 8547 の確定版（2026-10）は、今の公開鍵の方式に期限を決めました。期限は、作る物ではなく使う物に掛かります。今 Ed25519 で作った鍵も、2030 年までに移す計画を暗号の表に書きます。

| 種類 | 今の方式 | 2030 年のあと | 2035 年のあと | 移す先 | 出どころ |
|---|---|---|---|---|---|
| 署名 | ECDSA、EdDSA（Ed25519 を含む）、RSA | 非推奨 | 禁止 | ML-DSA（FIPS 204）、SLH-DSA（FIPS 205） | 表 2 と表 3 |
| 鍵の受け渡し | DH、楕円曲線の DH（X25519 を含む）、RSA | 非推奨 | 禁止 | ML-KEM（FIPS 203）。既定は ML-KEM-768 | 表 4 と表 5 |
| 共通鍵とハッシュ | AES、SHA-2、HMAC など | 128 ビット以上の強さなら今のまま | 同じ | 変えない | 4.1.3 節 |

非推奨は「理由を受け入れれば使える」で、禁止は「使えない」です。X25519 と Ed25519 の名前は NIST IR 8547 に出ません。それぞれ楕円曲線の DH と EdDSA の行に当たると読みました。

TLS のハイブリッドは RFC 10024（2026-08）が決めました。番号は IANA（番号の登録の機関）の TLS の群の表にあります。X25519MLKEM768 は番号 4588 で、推奨の印は Y です。標準になる前の Kyber の名前は 2 つあり、どちらも廃止の印 D です。X25519Kyber768Draft00 が 25497、SecP256r1Kyber768Draft00 が 25498 です。ハイブリッドは移る途中の手当てで、いずれ耐量子の方式だけに移ります（NIST IR 8547 の 3.2 節）。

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
| ハッシュ | MD5 と SHA-1 の呼び出し。hashlib、createHash、createHmac、openssl dgst。C# は MD5・SHA1・HMACMD5・HMACSHA1 の型と、HashAlgorithmName.MD5 と SHA1 | Python、JS、TS、シェル、C# |
| パスワード | パスワードの語を含む行で、速いハッシュを呼ぶ。openssl passwd | Python、JS、TS、シェル、C# |
| モード | ECB。CBC は WARN。C# は CipherMode.ECB と EncryptEcb、DES・TripleDES・RC2 の生成も落とす | Python、JS、TS、シェル、C# |
| nonce | nonce と IV の直書き。0 で埋めた値、文字列、固定の配列。C# は `aes.IV = new byte[16]` と、AesGcm の Encrypt に渡す `new byte[12]` | Python、JS、TS、シェル、C# |
| 乱数 | 鍵・トークン・セッションの語の近くの Math.random と random。Math.random().toString(36)。C# は `new Random(` と `Random.Shared` | Python、JS、TS、C# |
| 比較 | 署名・MAC・digest を == で比べる行。C# は SequenceEqual も落とす | Python、JS、TS、C# |
| 証明書 | verify=False、CERT_NONE、rejectUnauthorized: false、NODE_TLS_REJECT_UNAUTHORIZED=0、curl -k。C# は下の表 | Python、JS、TS、シェル、C# |
| JWT | algorithms を渡さない検証、none を含む algorithms、署名の検証の停止。C# は ValidateIssuerSigningKey・ValidateLifetime・RequireSignedTokens を false にする設定 | Python、JS、TS、C# |
| RSA | 3072 ビット未満の鍵、PKCS#1 v1.5 の暗号化、OAEP の無い openssl rsautl と pkeyutl。C# は `RSA.Create(2048)` などと RSAEncryptionPadding.Pkcs1 | Python、JS、TS、シェル、C# |
| 鍵交換（WARN） | 鍵交換の群の並びに ML-KEM の組が無いか、先頭に無い。auto と DEFAULT は版で中身が変わるので鳴らさない | nginx・Apache・OpenSSL の設定、Node の ecdhCurve、Go の CurvePreferences |
| 古い方式 | Kyber512・Kyber768・Kyber1024 の名前（X25519Kyber768Draft00、p256_kyber768 など） | 全部の言語と設定 |

C# の `.cs` は、`skills/csharp/scripts/cs_common.py` の字句の部品で、文字列とコメントを分けてから読みます。文字列やコメントに書いた型名では鳴りません。文字列で方式を選ぶ `HashAlgorithm.Create("MD5")` の形だけは、文字列の中身まで見ます。証明書は、次の書き方を落とします。

| 書き方 | 重さ |
|---|---|
| ServerCertificateCustomValidationCallback・RemoteCertificateValidationCallback・ServerCertificateValidationCallback が、常に true を返すラムダか delegate | FAIL |
| HttpClientHandler.DangerousAcceptAnyServerCertificateValidator | FAIL |
| SslStream の生成に、常に true を返す呼び戻しを渡す | FAIL |
| ServicePointManager.ServerCertificateValidationCallback に、ほかの呼び戻しを入れる（全部の通信に効く） | WARN |

見る範囲の既定は、main との分岐点から作業ツリーまでの差分の、足した行だけです。追っていない新しいファイルは、全部の行を足した行と見ます。古いコードを直させないためで、全体は `--all` のときだけ見ます。

鍵交換の群は、書き方を確かめた次の 6 つだけを読みます。Python の ssl と、ほかの道具の設定は読みません。

| 置き場 | 読む書き方 |
|---|---|
| nginx（.conf） | `ssl_ecdh_curve` と `ssl_conf_command Groups` |
| Apache（.conf） | `SSLOpenSSLConfCmd Groups` |
| OpenSSL の設定（.cnf と .conf） | 行の頭の `Groups =` と `Curves =` |
| Node（JS と TS） | `ecdhCurve` に文字列で渡した並び |
| Go（.go） | `CurvePreferences` に `[]tls.CurveID{…}` で渡した並び |

## --table が落とす物

`--table` は、前の 5 列がそろった表を暗号の表と見ます。後ろの 2 列が無い古い表は WARN にとどめ、2 列があるときは欄の中身まで見ます。

| 決まり | 落とす物 | 重さ |
|---|---|---|
| 暗号の表 | 表が無い、行が無い、欄が空 | FAIL |
| 暗号の表 | 「守る年数」か「量子への備え」の列が無い | WARN |
| 穴埋め | 雛形の `<…>` の欄が残っている | FAIL |
| 方式 | MD5・SHA-1・ECB・DES・RC4・PKCS#1 v1.5 | FAIL |
| 入れ替え | 周期の数が無い | FAIL |
| 鍵の置き場 | 鍵をコードか設定のファイルに置く | FAIL |
| 守る年数 | 年数が数で無い。10 年を超える行の鍵の受け渡しに ML-KEM が無い | FAIL |
| 量子への備え | 公開鍵を使う行（RSA・ECDSA・Ed25519・X25519・TLS・JWT・証明書など）に、移す先か期限が無い | FAIL |

移す先は、ML-KEM・ML-DSA・SLH-DSA・LMS・XMSS の名前で見ます。期限は「2030 年」のような年か、「移した」の語が印です。共通鍵だけの行は、空でなければ通します。

## 暗号でない用途の注釈

キャッシュのキーやファイルの指紋のように、改ざんの検出に使わない MD5 もあります。その行か直前の行に、次の形の注釈を書けば通します。

| 言語 | 注釈の形 |
|---|---|
| Python、シェル | `# 暗号ではない: キャッシュのキーに使うだけ` |
| JavaScript、TypeScript、C# | `// 暗号ではない: 画像のファイル名を揃えるだけ` |

注釈で通るのは [ハッシュ] と [乱数] の 2 つだけです。理由の無い注釈（コロンのあとが空）は通しません。C# では、コメントに書いた注釈だけを数え、文字列の中の注釈は数えません。Python の `usedforsecurity=False` も、暗号でない用途の印として通します。ほかの決まりは、注釈があっても落とします。パスワード・証明書・比較・JWT・nonce・モード・RSA・古い方式が当たります。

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
| NIST IR 8547 Transition to Post-Quantum Cryptography Standards（2026-10、<https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf>） | 決まり 9 の注と 12〜15。表 2〜5、1.1 節、3.2 節、4.1.2 節、4.1.3 節、4.2 節 |
| RFC 10024（<https://datatracker.ietf.org/doc/draft-ietf-tls-ecdhe-mlkem/>） | 決まり 13 と 16。TLS 1.3 のハイブリッドの鍵交換 |
| IANA の TLS Supported Groups の表（<https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml>） | X25519MLKEM768 の番号 4588 と推奨の印 Y、Kyber の名前の番号 25497 と 25498 の廃止 |

NIST IR 8547 と IANA の表の参照日は 2026-12-07 です。RFC 10024 は本文を開かず、IANA の表の参照の欄で番号を確かめました。

### 確かめていない物

一次情報の本文で確かめていない事実は、次の 3 つです。決まりには方式の名前だけを書き、関数と版の値は書きません。

- 確かめていないのは、ライブラリごとの ML-KEM と ML-DSA の関数の名前です。
- 確かめていないのは、nginx と Node が X25519MLKEM768 を受ける OpenSSL の版です。入れる前に、その版で名前が通るかを試します。
- Go は 1.24 から、既定で X25519MLKEM768 を使います。これは公開の記録からの知識で、今回は開いていません。
