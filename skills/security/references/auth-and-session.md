# アプリの認証とセッションの決まり

> **3 行でわかる要約**
> 1. ログインとトークンとセッションを設計するときの決まりを、出どころつきで並べた資料です。
> 2. 数値は NIST の SP 800-63B-4 と OWASP の表で決め、OAuth は RFC 9700 の推奨に合わせます。
> 3. 設計は `templates/auth-design.md` から書き、`scripts/auth-check.sh` を通してください。

## 用語

この節は、資料に出る略語をまとめたもので、2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 認可コードの流れ | ログインの後、短い使い捨ての番号（認可コード）をトークンに換える OAuth の流れ |
| PKCE | 認可コードの横取りを防ぐ仕組み。S256 はハッシュで照らす方式 |
| 公開クライアント | 秘密の鍵を安全に持てないアプリ。端末のアプリやブラウザだけのアプリ |
| 宛先（audience） | トークンを受けてよい API の名前 |
| リフレッシュトークン | 期限の切れたアクセストークンを、ログインし直さずに取り直すためのトークン |
| ID トークン | ログインした人が誰かを伝える、署名つきのトークン（OpenID Connect） |
| AAL | 求める保証の段。NIST の決まりで、AAL1〜3 の 3 段がある |
| パスキー | 端末の鍵で入る、フィッシングに強い認証（WebAuthn） |

## 流れとトークンの決まり

この節は OAuth と OpenID Connect の決まりで、どのクライアントにも同じ決まりを当てます。

| 決まり | 出どころ |
|---|---|
| 流れは認可コードと PKCE（S256）。パスワードの流れと暗黙の流れを使わない。戻り先の URL は完全一致で照らす | RFC 9700、OAuth 2.1 の草案 |
| 公開クライアントのリフレッシュトークンは、使うたびに入れ替える。古い物が使われたら、系列ごと無効にする | RFC 9700、Auth0 の文書（二次の情報） |
| アクセストークンに宛先を入れ、宛先の違うトークンを断る | RFC 9700 |
| ID トークンは iss・aud・署名・exp・nonce を確かめる。max_age を使うなら auth_time も確かめる | OpenID Connect Core の 3.1.3.7 節 |

## パスワードの決まり

この節は、パスワードの長さと保存の仕方と、失敗したときの扱いを決めます。パスワードを使わない設計なら、節にその理由を書きます。

| 決まり | 出どころ |
|---|---|
| 1 要素なら 15 字以上、多要素の中なら 8 字以上。64 字までは受ける | NIST SP 800-63B-4 |
| 文字の種類の決まりと定期の変更を求めない。漏れた語の一覧と照らして断る | NIST SP 800-63B-4、OWASP の Authentication Cheat Sheet |
| 保存は Argon2id（メモリ 19,456 KiB 以上・回数 2 以上・並列 1）か、表にある同じ強さの設定 | OWASP の Password Storage Cheat Sheet |
| 失敗の回数は、アカウントごとに 100 回までに絞る | NIST SP 800-63B-4 |
| 失敗の文・状態番号・時間は、どの失敗でも同じにする | OWASP の Authentication Cheat Sheet |

検査が通す保存の設定は、OWASP の表にある 4 種類だけです。Argon2id は、メモリと回数の組が表の 5 組のどれかを下回らなければ通します。ほかの 3 つの下限は、scrypt が N=2^17、bcrypt がコスト 10 です。PBKDF2 は、HMAC-SHA256 で 600,000 回を下限にします。

## セッションの決まり

この節はブラウザに渡すセッションの決まりで、期限は Cookie ではなくサーバーの記録で持ちます。

| 決まり | 出どころ |
|---|---|
| Cookie は Secure・HttpOnly・SameSite を明示し、名前に `__Host-` を付けて Domain を付けない | OWASP の Session Management Cheat Sheet |
| セッションの ID は、暗号用の乱数で 64 ビット以上 | 同上 |
| 何もしない時間と全体の期限をサーバーで持ち、保証の段に合わせる | NIST SP 800-63B-4 |
| ログインと権限の変わり目で ID を作り直す。ログアウトでサーバー側の記録を消す | OWASP の Session Management Cheat Sheet |
| メール・パスワード・支払いの変更では、もう一度ログインさせる | OWASP の Authentication Cheat Sheet |

NIST の決まりから写した、保証の段ごとの期限の上限は次の表のとおりです。

| 段 | 何もしない時間 | 全体 |
|---|---|---|
| AAL1 | 決まりなし | 30 日 |
| AAL2 | 1 時間 | 24 時間 |
| AAL3 | 15 分 | 12 時間 |

## 管理者の決まり

この節は権限を変えられる管理者の認証で、管理者はフィッシングに強い認証だけで入ります。

| 決まり | 出どころ |
|---|---|
| 管理者の認証はパスキーにする | NIST SP 800-63B-4 |
| パスキーの登録で、challenge・origin・rpIdHash・UP と UV の印・ID の重なりを確かめる | W3C の WebAuthn Level 3 の 7.1 節 |
| signCount を保ち、前より小さい値が来たら断る | W3C の WebAuthn Level 3 |

UP は利用者がその場にいる印で、UV は指紋や暗証番号で本人を確かめた印です。rpIdHash は登録したサイトの名前のハッシュで、別のサイトで作った鍵を断るのに使います。

## auth-check が落とす物

この節は検査の決まりの名前と落とす物の対応で、FAIL の行の角括弧にこの名前が出ます。

| 決まり | 落とす物 |
|---|---|
| 流れ、PKCE、戻り先 | 認可コードでない流れ、S256 でない PKCE、完全一致でない戻り先 |
| 宛先、入れ替え、ID トークン | 宛先の無いアクセストークン、入れ替えない公開のリフレッシュトークン、確かめる項目の欠け |
| パスワードの長さ、文字の決まり、漏れた語 | 短すぎる最短、64 字未満の最長、文字の種類と定期の変更の要求、照合の欠け |
| 保存、失敗の上限、失敗の応答 | 表に無い保存、100 回を超える上限、失敗ごとに違う応答 |
| Cookie、セッションの ID、期限 | `__Host-` と 3 つの属性の欠け、Domain、64 ビット未満の ID、段の上限を超える期限 |
| 作り直し、ログアウト、再ログイン | 作り直しの欠け、サーバーで消さないログアウト、再ログインの欠け |
| 管理者 | パスキーでない認証、登録の確かめの欠け、signCount の欠け |

auth-check が見るのは設計書だけで、コードは見ません。コードの中でパスワードを速いハッシュにかける誤りは、`skills/crypto/scripts/crypto-check.sh` が差分の行から落とします。

## 出典

決まりの根拠にした資料で、参照日はどれも 2026-12-01 です。

| 資料 | 使った所 |
|---|---|
| RFC 9700（<https://datatracker.ietf.org/doc/html/rfc9700>） | 流れ、PKCE、戻り先、宛先、リフレッシュトークンの入れ替え |
| OAuth 2.1 の草案（<https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/>） | パスワードの流れと暗黙の流れを外す |
| OpenID Connect Core 1.0（<https://openid.net/specs/openid-connect-core-1_0.html>） | ID トークンの確かめ |
| NIST SP 800-63B-4（<https://pages.nist.gov/800-63-4/sp800-63b.html>） | パスワードの長さ、失敗の上限、期限、フィッシングに強い認証 |
| OWASP の Session Management Cheat Sheet（<https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html>） | Cookie、ID の長さ、作り直し |
| OWASP の Authentication Cheat Sheet と Password Storage Cheat Sheet（<https://cheatsheetseries.owasp.org/>） | 失敗の応答、再ログイン、保存の設定 |
| W3C WebAuthn Level 3（<https://www.w3.org/TR/webauthn-3/>） | パスキーの登録の確かめ、signCount |
| Refresh Token Rotation（<https://auth0.com/docs/secure/tokens/refresh-tokens/refresh-token-rotation>） | 系列ごとの無効（二次の情報） |
