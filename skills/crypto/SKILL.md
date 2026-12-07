---
name: crypto
description: 暗号を使うコードと設計書を、守りの側の 16 の決まりで書き、検査で落とす。共通鍵は認証つき暗号（AES-GCM か ChaCha20-Poly1305）にして ECB を使わず、nonce は鍵ごとに 1 回だけ作り、MD5 と SHA-1 を改ざんの検出と署名に使わない。鍵とトークンは暗号用の乱数で作り、MAC と署名は定数時間で比べ、証明書の検証を切らず、JWT は alg を固定し、RSA は 3072 ビット以上と OAEP か PSS にする。鍵はエンベロープ暗号で包み、入れ替えの周期と漏れたときの作り直しを設計書の暗号の表に書く。量子への備えとして、表に守る年数と、公開鍵の移す先（ML-KEM・ML-DSA）と期限（2030 年に非推奨）を書き、新しい通信の鍵交換は X25519MLKEM768 を先頭に置き、標準前の Kyber の名前を使わない。crypto-check は既定で main との差分の足した行だけを見て、Python・JavaScript・TypeScript・シェル（openssl）・C# と TLS の鍵交換の設定の誤りを落とす。暗号でない用途の MD5 は「暗号ではない: 理由」の注釈で通す。パスワードの保存の決まりは security の auth-and-session.md が持つ。攻撃のコードは書かない。Use when writing or reviewing code or designs that encrypt, hash, sign, verify, generate keys or tokens, configure TLS, or handle JWTs and key management, or plan a post-quantum migration. Triggers: 暗号, 暗号化, 復号, ハッシュ, 署名, 鍵の管理, 鍵の入れ替え, TLS の設定, 証明書の検証, 乱数, HMAC, nonce, JWT の検証, KMS, エンベロープ暗号, 耐量子, 量子, ML-KEM, ML-DSA, X25519MLKEM768, post-quantum, crypto-check.
---

# crypto — 暗号を使う所を、決まりと差分の検査で守る

## いつ使うか

暗号を使うコードと設計の作成と、その差分のレビューで使う。当たるのは、保存するデータの暗号化と Webhook（外からの通知）の署名である。トークンと鍵の乱数、TLS（通信の暗号化）の設定、JWT の検証、鍵の管理も同じに扱う。今の公開鍵の方式から、耐量子暗号（量子計算機でも破れない方式）へ移す計画にも使う。パスワードの保存は `skills/security/references/auth-and-session.md` に従い、ログインとセッションの設計は `security` スキルで書く。このスキルは守りの側の決まりだけを持ち、攻撃のコードと穴のあるサンプルは作らない。

## 先に読むもの

- `references/crypto-rules.md`（16 の決まりと出どころ、決まり 9 の期限の注、2 つの検査の分け方、検査が落とす物、注釈の形）。
- `references/choosing-algorithms.md`（守りたい性質から方式を選ぶ表、長さと数値）。
- `references/envelope-and-rotation.md`（エンベロープ暗号の仕組み、通常の入れ替え、漏れたときの作り直し）。
- `templates/crypto-table.md`（設計書に置く暗号の表の雛形）。
- `examples/safe-usage.md`（安全な使い方のコード片。C# の節もある）と `examples/crypto-table-example.md`（暗号の表の記入例）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 守りたい性質（読ませない・書き換えを見抜く・本人の印）を先に決めたか。暗号化だけで改ざんは止まらない。
2. 標準のライブラリの高い水準の API だけを使ったか。自分で組んだ暗号と、低い水準の部品の組み合わせを置いていないか。
3. nonce と鍵とトークンは、暗号用の乱数で毎回作ったか。直書きと使い回しが無いか。
4. 鍵がコードと設定のファイルの外にあり、入れ替えの周期と漏れたときの作り直しが決まっているか。
5. 検査の FAIL を、注釈で黙らせていないか。注釈が通すのは、暗号でない用途の MD5・SHA-1・乱数だけである。
6. 公開鍵を使う所ごとに、守る年数と、移す先と期限を決めたか。長く守る物ほど、鍵の受け渡しを先に移す。

## 手順

1. 守る物を並べる。データ・通信・トークン・署名ごとに、守りたい性質を 1 行で書く。終わりの印: 守る物ごとに性質が 1 つ以上ある。
2. 方式を選ぶ。`references/choosing-algorithms.md` の表から、用途ごとに方式とライブラリの関数を決める。表の「使わない方式」は選ばない。新しく作る通信の鍵交換は、X25519MLKEM768 を先頭に置く。方式と鍵の長さは 1 か所の設定に置き、コードに散らさない。
3. 鍵の置き場と入れ替えを決める。保存するデータはエンベロープ暗号にし、`references/envelope-and-rotation.md` の順で入れ替えと作り直しを書く。
4. 設計書に暗号の表を置く。`templates/crypto-table.md` を設計書の節に写して埋める。守る年数と量子への備えは、`references/crypto-rules.md` の決まり 9 の注の期限で書く。終わりの印: `scripts/crypto-check.sh --table <設計書>` が PASS で、WARN も無い。
5. 実装する。`examples/safe-usage.md` の形を写し、鍵は KMS か秘密の置き場から読む。パスワードの保存は `skills/security/references/auth-and-session.md` に従う。
6. 差分を検査する。`scripts/crypto-check.sh`（既定は main との分岐点からの足した行）を回す。比べる先が違えば `--base <ブランチ>` を付け、見るファイルを絞るときは、パスを渡す。終わりの印: `RESULT: PASS`。
7. FAIL を直す。行の角括弧の決まりを `references/crypto-rules.md` の表で引き、直し方のとおりに直す。暗号でない用途の MD5 だけは、理由を添えた注釈で残してよい。
8. 古いコードの FAIL は直さない。`--all` で見つけた範囲外の FAIL は、件数と場所を報告に書いて渡す。
9. 文書の検査を通す。書いた設計書に `tools/check-file.sh` を回す（他のプロジェクトでは `tmp/tools/check-file.sh`）。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 暗号の表 | 設計書の「暗号の表」の節（`tmp/flow/<件名>/` の設計書か実装計画） | 承認する人、実装するバックエンド、鍵の置き場を作るインフラ |
| 暗号を使うコード | 対象のリポジトリの差分 | レビューする人（`git-review` の手順で同じ検査を回す） |
| 検査の結果 | 完了報告か PR 文の確かめたことの節に、RESULT の行を写す | 取りまとめ役 |

範囲外の FAIL（古いコード）は、直さずに件数と場所だけを渡す。直すかどうかは依頼者が決める。

## 禁止

- 暗号の攻撃のコード、攻撃の手順、穴のあるサンプルのアプリを書くこと。試験の負例は、使い方の誤りを示す 1〜3 行のコード片に限る。
- 暗号を自分で組むこと。ECB、MAC の無い CBC、MD5 と SHA-1 の署名、固定の nonce を選ぶこと。
- 鍵・秘密・トークンの値を、コード・設定のファイル・文書・ログに書くこと。
- 注釈「暗号ではない」で、パスワード・証明書・比較・JWT・nonce・モード・RSA の FAIL を黙らせること。
- パスワードの保存の決まりを、このスキルの文書に書き写すこと。持ち主は `security` の参考資料である。
- 頼まれていない古いコードを、新しい検査に合わせて直すこと。

## 提出前の確認

1. `bash skills/crypto/scripts/crypto-check.sh`（差分の足した行）が PASS。比べる先が main でなければ `--base` を付けた。
2. 設計書に暗号の表があり、`bash skills/crypto/scripts/crypto-check.sh --table <設計書>` が PASS。守る年数と量子への備えの列がある。
3. 方式と鍵の長さが 1 か所の設定にあり、差し替えでコードを直さずに済む（決まり 14。人が確かめる）。
4. 残した注釈「暗号ではない」の全部に、理由が書いてある。
5. 書いた文書の `bash tools/check-file.sh <ファイル>` が PASS。
