---
name: security
description: ソースコードから手元で起こしたアプリ（宛先は 127.0.0.1・localhost・::1）と自社のコードだけを、対象の持ち主の許可のもとで攻撃者の目で試す。クラウドの環境は、検証環境でも対象にしない。RoE（交戦規則）・侵入テストの計画・発見ごとに 5 点（できてしまうこと・再現・直し方・再検証・重さの根拠）をそろえた報告・攻撃の段階ごとの検知の行列を書く。RoE は roe-check、報告は report-check、CVSS 4.0 の点数は cvss4 で機械で落とす。設計の段の脅威モデル（4 つの問い・信頼の境界・STRIDE）は threat-model-check で落とす。アプリのログインとセッションの設計（OAuth と PKCE、トークン、パスワード、Cookie、パスキー）を書き、auth-check で落とす。MCP の設定は mcp-config-check、Web の守りの設定（ヘッダー・CORS・SSRF ほか）は web-hardening-check で落とす。Use when doing a security review or threat modeling, writing rules of engagement, planning or reporting a penetration test, scoring vulnerabilities with CVSS 4.0, building a detection matrix, or asking for a fix and retest. Also for app login, OAuth, tokens, passwords, session cookies, passkeys, MCP server configs and web hardening. Triggers: 認証, ログイン, セッション, OAuth, PKCE, パスワード, Cookie, パスキー, 多要素, セキュリティ, セキュリティレビュー, 侵入テスト, ペンテスト, 脅威モデル, 脅威モデリング, STRIDE, 信頼の境界, 攻撃者の目, RoE, 交戦規則, CVSS 4.0, 脆弱性, 再現の手順, 再検証, 検知の行列, OWASP, 認可の穴, なりすまし, MCP, .mcp.json, CORS, SSRF.
---

# security — 許された対象だけを攻撃者の目で試し、直しと再検証まで渡す

## いつ使うか

秘書の受付票で、依頼の型が「セキュリティレビュー」「侵入テスト」「脅威の見立て」のとき。配るコード（アプリとして動くソースコード）を変えた実装の終わりにも、検証の段として回す。攻撃の相手は、ソースコードから手元で起こしたアプリだけで、クラウドや本番には送らない。インフラは見ない。直すのはバックエンド・フロントエンド、検知の規則を作るのは SRE で、このスキルでは決めない。

アプリのログインとセッションを設計する依頼でも使う。設計は `templates/auth-design.md` から書き、バックエンドの設計と実装計画から指してもらう。

設計の段で何がまずくなりうるかを決める依頼（脅威モデル）でも使う。設計書の承認の前に `templates/threat-model.md` から書き、設計が変わるたびに直す。

## 先に読むもの

- `.company/security/CLAUDE.md`（ペルソナ）と `.company/DELIVERY.md`、`.company/rules/evidence-and-safety.md`。
- 対象の設計と実装。バックエンドの計画 `tmp/flow/<件名>/backend-plan.md`、インフラの設計、SRE の盲点。無ければ秘書に戻す。
- `references/roe-and-scope.md`（RoE の 6 項目、許可の線、止める条件）と `references/attack-table.md`（攻撃の表 A01〜A12 と OWASP ASVS 5.0.0 の要件、道具が守る 9 つの線）。
- `references/five-points-and-retest.md`（誤検知の確かめ、発見の 5 点、再現と再検証の命令、攻撃のコードを書かない線、OWASP の項目と直す役）。
- `references/cvss4-scoring.md`（基本の 11 個の値の選び方、計算の手順、表の出典）。
- `references/detection-matrix.md`（4 つの列、段階の分け方、盲点の扱い）。
- `references/auth-and-session.md`（OAuth と OpenID Connect の流れとトークン、パスワードの長さと保存、セッションの Cookie と期限、管理者のパスキー）。
- `references/web-hardening.md`（Web の守りの 10 の決まり、推すヘッダーの全文、コードと保存したヘッダーの検査の決まり、許す注釈）。雛形は `templates/web-hardening/`（Express・Next.js・FastAPI）、完成例は `examples/web-hardening/`。
- `skills/architect/references/agents-and-mcp.md` の 6 節（MCP の設定の 6 つの決まり）と、完成例 `examples/mcp-config/`。
- `references/threat-modeling.md`（脅威モデルの 7 つの決まり、STRIDE の 6 種と 4 つの扱い、検査の札、architect の設計書の「### 脅威」とのつなぎ）。完成例は `examples/threat-model-order-api.md`。
- `templates/`（`roe.md`、`standing-roe.md`、`pentest-plan.md`、`pentest-report.md`、`detection-matrix.md`、`auth-design.md`、`threat-model.md`）と `examples/`。見本の API は `samples/api/`、脆弱性を仕込んだ試験の的は `evals/vulnerable-app/`。

## 判断の観点

1. 道具を向ける先は、ソースコードから手元で起こしたアプリで、対象の持ち主が署名した RoE の範囲の中か。宛先は 127.0.0.1・localhost・::1 だけ。クラウドの環境は、検証環境でも、所有の確認があっても外。範囲の表に無い宛先は、同じ機械の上でも外。
2. RoE を先に結んだか。範囲・許可・連絡先・期間・止める条件・やらないことの 6 つを書き、対象の持ち主の署名と日付を得てから始める。
3. 発見は「何ができてしまうか」を証拠で示したか。証拠は応答とログの抜粋と試験の名で、鍵と個人の情報は入れない。
4. 守る側が文書だけで直しと再検証を再現できるか。再現は命令の形、再検証は合否の分かる期待の値つき。
5. 重さは CVSS 4.0 の基本の値で採り、11 個の値ごとに理由を書いたか。点数は手で出さず `scripts/cvss4.sh` で出す。
6. 入られたあとも見えるか。攻撃の段階ごとに、ログ・検知・通知・検証がそろっているか。埋まらない升は盲点として渡す。

## 手順

1. 入力を読み、守りたい物と攻撃者の見立てを書く。終わりの印: 攻撃者ごとに持っている物と狙いを 1 行で言える。
2. RoE を書く。依頼ごとは `templates/roe.md`、ローカルでの攻撃を毎回回すプロジェクトは `templates/standing-roe.md`（常設の RoE）から書く。対象は、ソースコードから手元で起こすアプリの写しだけにする。クラウドの環境は、検証環境でも範囲に書かない。宛先は 127.0.0.1・localhost・::1 で書き、所有の確認と、宛先ごとの写しの置き場を範囲の表に書く。終わりの印: `scripts/roe-check.sh <RoE>` が PASS（手元の外の宛先は、所有の確認があっても落ちる）。
3. 秘書を通して、対象の持ち主の署名と日付をもらう。署名が無いうちは、道具を 1 つも向けない。
4. 計画を `templates/pentest-plan.md` から書く。攻撃者ごとに試すことを、要求 1 本と「穴とみなす応答」で決め、OWASP API Security Top 10 の項目に結びつける。
5. 試す。依頼ごとは手で、ローカルでの攻撃を毎回回すときは `scripts/attack-run.sh`（表の手口を送り、9 つの線を自分で守る）。宛先は 127.0.0.1 だけにする。攻撃の台帳は `scripts/attack-check.sh` で検査し、tmp の下に置いて PR 文には貼らない。止める条件に当たったら、すぐに止めて秘書へ知らせる。
6. 候補ごとに誤検知でないかを確かめ、報告の「誤検知の確かめ」の表に書く。言い直し・前提・2 回の再現・守りの層・反対の側の 5 つを `references/five-points-and-retest.md` の順で当て、誤検知は捨てた理由と一緒に残す。終わりの印: 発見にする候補が全部「本物」の行を持つ。
7. 本物の穴ごとに、報告の型で 5 点を書く。再現は穴のある版、再検証は直した版に送る命令にする。再検証は、再現と同じ写しを直して立てた RoE の宛先に向け、名を挙げる試験はその写しの置き場の中の物にする。期待の値は「期待: `404`」の形で書く。
8. 採点する。11 個の値を選び、`scripts/cvss4.sh '<CVSS:4.0/…>'` で点数と重さを出し、根拠の表に値ごとの理由を書く。
9. 検知の行列を `templates/detection-matrix.md` から書く。攻撃の段階を 4 つ以上並べ、ログの列から埋める。手元で検証の命令を回し、ログの行数を書く。
10. 検査を通す。`scripts/report-check.sh --roe <RoE> <報告>`、`scripts/cvss4.sh --report <報告>`、`scripts/report-check.sh --matrix <行列>`、`tools/check-file.sh` を各文書に回す。読み手テストは取りまとめ役が `editor` で行う（セキュリティからは呼べない）。
11. 渡す。発見と再検証の依頼はバックエンドとフロントエンドへ、設計と権限の穴はインフラへ、検知すべき経路と盲点は SRE へ渡す。
12. 直ったと言われたら、報告の再検証の命令をそのまま回す。全部の期待の値が出たら、報告の状態と再検証の結果の表を直す。
13. ログインとセッションの設計を頼まれたら、`templates/auth-design.md` から流れ・トークン・パスワード・セッション・管理者の 5 節を書く。終わりの印: `scripts/auth-check.sh <設計>` が PASS。
14. 暗号を使う所は、`skills/crypto/SKILL.md` を開いて決まりを当てる。当たるのは、保存の暗号化・署名・トークンの乱数・TLS の設定・JWT である。コードの差分には `skills/crypto/scripts/crypto-check.sh` を回し、`RESULT: PASS` を確かめる。設計書を見るのは auth-check で、コードを見るのは crypto-check である。

15. 差分に MCP の設定ファイル（.mcp.json、mcp.json、mcp_config.json、claude_desktop_config.json）があれば、`scripts/mcp-config-check.sh --base main <ディレクトリ>` を回す。終わりの印: `RESULT: PASS mcp-config-check`。docker の札だけの WARN は、digest で止めるか、止めない理由を報告に書く。
16. 配るコードの差分に、Web の守りの設定を当てる。`scripts/web-hardening-check.sh --base main <ディレクトリ>` を回す。依頼者が手元の宛先（127.0.0.1・localhost・::1）から `curl -sI` で保存したヘッダーがあれば、`--headers <ファイル>` も回す。手元が HTTP だけなら `--http-only <理由>` を付ける。終わりの印: どちらも `RESULT: PASS web-hardening-check`。SSRF とアップロードの WARN は、直すか、直さない理由を報告に書く。
17. 脅威モデルを頼まれたら、`templates/threat-model.md` から書く。作る側の役割と一緒に、4 つの問いの順で図・STRIDE の表・扱いを埋める。AI の機能があれば、モデルの揺れの小節を書き、architect の設計書の「### 脅威」の番号を指す（`references/threat-modeling.md` の 6 節）。終わりの印: `scripts/threat-model-check.sh <文書>` が PASS。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| RoE | `tmp/flow/<件名>/roe.md` | 秘書（対象の持ち主の署名をもらう） |
| 侵入テストの計画 | `tmp/flow/<件名>/pentest-plan.md` | 秘書（承認伺いに範囲・期間・止める条件を写す） |
| 侵入テストの報告 | `tmp/flow/<件名>/pentest-report.md` | バックエンド、フロントエンド（直しと再検証）、インフラ（設計と権限の穴） |
| 検知の行列 | `tmp/flow/<件名>/detection-matrix.md` | SRE（検知すべき経路と盲点）、バックエンド（ログの項目） |
| 認証とセッションの設計 | `tmp/flow/<件名>/auth-design.md` | バックエンド（設計と実装計画から指す）、フロントエンド（ログインの画面と Cookie） |
| 攻撃の台帳と結果の節 | `tmp/.verify/attack-<日付>.json` と完了報告の「攻撃の結果」の節 | 秘書（門で攻撃の結果を見る）、直す役 |
| Web の守りの設定の検査の結果 | 完了報告の検証の欄（RESULT の行と WARN の行） | バックエンド、フロントエンド（直す役） |
| 脅威モデル | `tmp/flow/<件名>/threat-model.md` | アーキテクト（設計書から指す）、バックエンド（守りと確かめ方の試験）、取りまとめ役（受け入れる行の判断） |

秘書には、要約 10 行以内・未解決の対立・承認が要る判断の 3 つを `skills/secretary/templates/reply-from-role.md` の型で返す。承認が要るのは、RoE の署名と範囲の追加と破壊的な試験である。直す前の穴を関係者の外に知らせるときも承認が要る。

## 禁止

- ソースコードから手元で起こしたアプリ（宛先は 127.0.0.1・localhost・::1）と自社のコードのほかに、道具を向けない。クラウドの環境（AWS などの検証環境と開発環境）には、所有の確認や署名があっても向けない。範囲と許可と連絡先を書いた RoE（交戦規則）が無ければ始めない。
- 本番の環境と本物の AWS のアカウントへの要求。第三者の資産（他人のサーバー、外の網、外の部品の配布元）への到達。
- 署名と止める条件の無い破壊的な試験。負荷をかけて止める試験、データを消す試験。
- 攻撃のコードを報告に書く。その場で書いたプログラム、隠した命令、攻撃の道具の呼び出しを命令に入れる。
- 修正前の穴を、関係者（依頼者・対象の持ち主・秘書・直す役）の外に広げる。
- 鍵・パスワード・個人の情報を、文書とログと出力に書く。試験の鍵は試すたびに作り、終わったら消す。
- パスワードの流れと暗黙の流れを設計に入れる。パスワードを速いハッシュか戻せる形で保存する。Cookie の期限だけでセッションを切る。
- 測っていない数値を実測と書く。点数を手で計算して書く。
- 他の役割の判断を代行する。承認のない commit・push・Issue と PR の作成。
- 検査のために、セキュリティの役が宛先へ要求を送ってヘッダーを取る。保存は依頼者が手元の宛先から行い、検査はファイルを読むだけにする。
- 守りのヘッダーを切る設定を、理由の注釈なしに入れる。script-src の 'unsafe-inline' と、資格情報を許す CORS の `*` を残す。

## 提出前の確認

1. `scripts/roe-check.sh <RoE>` が PASS で、対象の持ち主の署名と日付がある。
2. `scripts/report-check.sh --roe <RoE> <報告>` と `scripts/cvss4.sh --report <報告>` が PASS。発見の全部に、誤検知の確かめで「本物」の行がある。再現・再検証・試験は、RoE の範囲の宛先と写しの置き場に合っている。
3. `scripts/report-check.sh --matrix <行列>` が PASS。検証の命令を手元で回した結果を行列に書いた。
4. 再検証の命令を直した版で回し、全部の期待の値が出た。宛先は RoE の範囲の中だけだった。
5. 各文書の `tools/check-file.sh` と `tools/check-refs.sh` が PASS。
6. 秘書に返す 3 つ（要約・未解決の対立・承認が要る判断）が `skills/secretary/scripts/reply-check.sh` を通る。
7. 認証とセッションの設計を書いたときは、`scripts/auth-check.sh <設計>` が PASS。
8. MCP の設定を見たときは、`scripts/mcp-config-check.sh` が PASS。
9. 配るコードを変えたときは、`scripts/web-hardening-check.sh --base main <ディレクトリ>` が PASS。保存したヘッダーがあれば、`--headers <ファイル>` も PASS。
10. 脅威モデルを書いたときは、`scripts/threat-model-check.sh <文書>` が PASS。受け入れる行の全部に、決めた人がいる。
