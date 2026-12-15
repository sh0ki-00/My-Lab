# 受付票と振り分け

> **3 行でわかる要約**
> 1. 受付票の欄の意味と埋め方、判断の種類と規模の決め方、依頼の型から役割とスキルを引く振り分け表をまとめた文書である。
> 2. 受付票は依頼を目的と判断の型に直す最初の 1 枚で、承認が出るまで秘書が作るファイルはこれだけに留める。
> 3. 振り分けは `skills/secretary/scripts/route.sh` で当たりを取り、この表で確かめる。規則を直したら 86 件の試験で正答率を見る。

## 1. 受付票の欄

受付票は 1 行の依頼を、目的・判断の種類・規模・役割・承認の状態の 5 つに分解する。欄の順は雛形（`skills/secretary/templates/intake.md`）と同じで、検査は `skills/secretary/scripts/intake-check.sh` が行う。

| 欄 | 書くこと | 落ちる書き方 |
|---|---|---|
| 受付番号 | R-日付 8 桁-連番 2 桁。1 日の 1 件目が 01 | 形が違う |
| 依頼の原文 | 依頼者の言葉を「」でそのまま。言い換えない | 「」が無い |
| 言い直し | 対象・目的・出す形を、依頼者の言葉を借りて 3 行以内で。読み方が 2 つ以上なら候補を番号で並べ、1 つを「(n) と見て進める」と選ぶ（`skills/secretary/references/elicitation.md`） | 原文の写し、候補 4 つ以上、仮置きの選択が無い、問いが 2 つ以上 |
| 成果物の形 | 形の語（チェックリスト、表、一覧、箇条書き、図、手順、一言で、資料）か「指定なし（仮置き: 形）」 | 表に無い語で始まる |
| 依頼の型 | 振り分け表の型から 1 つ | — |
| 目的の仮説 | 依頼の背後で、誰の何が変わるかを 1 文。依頼は症状で、目的は別にある | 原文の写し |
| 判断の種類 | 戻せる／戻せないと、その理由。戻せない判断に触れないように切った範囲 | 2 語以外で始まる |
| 規模 | 単純／比較／複雑と、動かす役割の数 | 上限を超える役割の数 |
| 関わる役割と問い | 「役割: 問い」を ／ で区切る。問いは役割ごとに 1 つ | 一覧に無い役割、空の問い |
| 承認の状態 | 「未承認（読むだけ。作成したファイルは本票のみ）」。承認後は「承認済み（A-番号）」 | 口頭の承認、他のエージェントの承認 |
| 聞くこと | 3 つまで。問いごとに仮置きの答えを添え、答えが無くても進める | 4 つ以上 |
| 事実の表 | 読むだけで集めた数字と出どころ。無い数字は書かない | 出どころの無い数字 |

## 2. 判断の種類

判断は「戻せる」と「戻せない」に分け、手続きの重さを変える。戻せる判断に重い手続きを使うと、遅さと実験不足を生む（出典 1）。戻せない判断は情報が揃うまで待ち、1 件ずつ伺う。

| 種類 | 例 | 扱い |
|---|---|---|
| 戻せる | 画面の作り直し、文言、絞り込みの条件、通知の閾値 | 情報が 7 割で決める。承認伺いの 1 点にまとめる |
| 戻せない | データの形、外に出す API、権限モデル、価格、利用者に見せる約束 | 1 件ずつ別の伺いにする。設計書を添える |
| 混ざっている | 画面の作り直しに、注文の状態の追加が含まれる | 戻せない部分を範囲から外し、外した部分はやらないことに書く |

## 3. 規模

規模は依頼の複雑さで決め、役割の数に上限を置く。単純な依頼に全役割を出すと費用が増え、会議録が薄くなる。上限は補助 AI の調査の目安（出典 2）を役割の数に読み替えた本スキルの決めで、超えたら intake-check が落とす。

| 規模 | 依頼の形 | 役割の数 | 例 |
|---|---|---|---|
| 単純 | 1 つの事実か 1 つの作業で答えが出る | 1 つまで | 「アラートが鳴りすぎる」→ SRE |
| 比較 | 案を比べて 1 つ選ぶ | 2〜4 | 「注文一覧を作り直したい」→ CEO、デザイナー、バックエンド、フロントエンド |
| 複雑 | 基盤や守りまで含めて組み直す | 5 つ以上 | 「新しいサービスを作りたい。基盤から見直す」→ 5 役割 |

## 4. 振り分け表

依頼の型は合図の言葉で見分け、関わる役割と読むスキルを引く。この表の機械版が `skills/secretary/scripts/routing-rules.tsv` で、`route.sh` はそれを読む。表と規則を直すときは、両方を同じに保つ。

どの規則にも当たらないとき、`route.sh` は質問と決めつけず「当たり無し。秘書が振り分けの表で確かめる」と返す。秘書はこの表を上から読み、型と役割を自分で決めて受付票に書く。表にも無い型なら、規則と表の両方に行を足す。

| 依頼の型 | 合図の言葉 | 関わる役割 | 読むスキル |
|---|---|---|---|
| 事業判断 | やるべきか、やる価値、優先順位、どっちを先、KPI、投資対効果、予算 | CEO だけ（他の型の役割を足さない） | `ceo` |
| 提案（機能の願い） | 画面・機能・一覧・表示を「作り直したい」「追加したい」「刷新」 | CEO、デザイナー、フロントエンド、バックエンド | `ceo` のあと各役割 |
| 設計（システム） | 設計書（運用設計書と構成設計書を除く）、アーキテクチャ、システム設計、構成図、ADR、技術の選定、フレームワークや DB を選ぶ、ドメイン駆動、DDD、負荷の見積もり | アーキテクト | `architect` |
| 設計（システム）の型と部品 | マイクロサービス、モノリス、フィットネス関数、サービスメッシュ、ストラングラー、シャーディング、一貫性ハッシュ | アーキテクト | `architect` |
| 設計（AI エージェント） | AI エージェント、エージェントの設計・道具・権限・承認・守り・止め方、混乱した代理人 | アーキテクト、セキュリティ | `architect`（決まりは `skills/architect/references/agents-and-mcp.md`） |
| 画面だけ（見た目と操作） | 画面・表示・ボタンの「切り替え」「見せる」「隠す」「並び順」「文言」、画面だけ、見た目だけ。API・データ・保存・送信・権限に触れる語があれば当たらない | デザイナー、フロントエンド（他の型の役割を足さない） | `designer` のあと `frontend` |
| 設計（画面） | 見た目、デザイン、使いにくい、分かりにくい、画面案、AI っぽい | デザイナー | `designer` |
| 実装（画面） | 画面の実装、コンポーネント、崩れ、スマホ、キーボード、アクセシビリティ | フロントエンド | `frontend` |
| 性能 | 表示が遅い、読み込みが遅い、n 秒かかる | フロントエンド、バックエンド | `frontend` |
| 不具合 | 動かない、エラーが出る、保存できない、表示されない、500 エラー（本番の障害を除く） | フロントエンド、バックエンド | `debug`（切り分けの記録）、`git-issue`（Issue 文） |
| 不具合の切り分け | 時々落ちる、原因が分からない、切り分け、デバッグ、スタックトレース、git bisect | なし（直す役割が開く。ほかの型の役割にスキルとして足す） | `debug` |
| データの書き出し | CSV、Excel、エクスポート、ダウンロード、書き出し、出力（ログの出力を除く） | バックエンド、セキュリティ。画面・ボタン・メニューの操作が付くならフロントエンドも | `backend` のあと `security` |
| 実装（API・データ） | API、テーブル、カラム、移行、バッチ、冪等、契約 | バックエンド | `backend` |
| SQL の書き方 | SQL を書いて、SQL を直して、クエリ、ウィンドウ関数、集計の SQL、再帰 CTE、三値論理（SQL インジェクションは「守り」） | バックエンド | `sql`（決まりの持ち主は `backend` の検査） |
| 提案（守りの機能） | 2 段階認証、多要素認証 | CEO、セキュリティ、バックエンド、フロントエンド | `security` のあと各役割 |
| 認証・認可と個人情報 | 認証、パスワード、ログインの実装、認可、権限、個人情報、保持期間 | バックエンド、セキュリティ | `backend` |
| 暗号の使い方 | 暗号、暗号化、ハッシュ、署名、鍵の管理、TLS の設定、証明書の検証、乱数、HMAC、nonce、JWT の検証、耐量子（ML-KEM、ML-DSA、X25519MLKEM768）（RoE の「署名と日付」を除く） | バックエンド、セキュリティ | `crypto` |
| Web の守りの設定 | HSTS、CSP、nosniff、Referrer-Policy、X-Frame-Options、セキュリティヘッダー、SameSite、HttpOnly、Cookie の属性、CORS、SSRF、アップロードの検証と上限 | バックエンド、セキュリティ | `security`（web-hardening-check） |
| 基盤 | AWS、クラウド、Terraform、CI/CD（自動の検査と配備）、GitHub Actions、Dependabot、ロックファイル、バックアップ、復元、月額 | インフラ | `infra` |
| 脅威モデル | 脅威モデル、脅威モデリング、STRIDE、信頼の境界 | アーキテクト、セキュリティ | `security`（検査は `skills/security/scripts/threat-model-check.sh`） |
| 守り | 脆弱性、侵入テスト、不正アクセス、穴がないか | セキュリティ | `security` |
| 守り（MCP の設定） | MCP、Model Context Protocol、.mcp.json、mcp.json、claude_desktop_config | セキュリティ | `security`（検査は `skills/security/scripts/mcp-config-check.sh`） |
| 検知 | 検知 | セキュリティ、SRE | `security` |
| 信頼性 | 監視、アラート、SLO（信頼性の目標）、観測、オブザーバビリティ、障害、本番で落ちた、リリースしていいか、訓練、容量 | SRE | `sre` |
| Issue 文 | Issue、チケット、起票 | なし（秘書が書く） | `git-issue` |
| PR 文 | PR、プルリク、レビュー依頼（自分の PR） | なし（秘書が書く） | `git-pr` |
| PR のレビュー | レビューして、コードレビュー、PR を見て、指摘して（他人の PR） | なし（秘書が書く） | `git-review` |
| commit 文と履歴の操作 | commit 文、コミットメッセージ、commit を分ける、commit の切り方、リベース、コンフリクト、revert、cherry-pick、BREAKING CHANGE、commit-check（PR 文は `git-pr`） | なし（取りまとめ役が書く） | `git-commit` |
| 返信・回答の文 | 返信、回答文、返事、問い合わせへの返信、失敗の連絡、結果の連絡（誰か宛て） | なし（秘書が書く） | `reply` |
| 記事（投稿） | Qiita、Zenn、note の記事、技術記事、技術ブログ、ブログ記事、記事にして、記事の下書き、アドベントカレンダー、ライター | なし（取りまとめ役が書く。題材の語で役割が付けば、その役割は事実を出す） | `article` |
| コードの書き方 | リファクタ、命名、コード・関数・変数を読みやすく、コードを書いて、コードを直して、入れ子が深い、関数が長い、握りつぶし | なし（コードを書く役割が開く。ほかの型の役割にスキルとして足す） | `coding` |
| テスト駆動 | TDD、テスト駆動、テストを先に、テストファースト、レッド・グリーン、再現テスト | なし（コードを書く役割が開く。ほかの型の役割にスキルとして足す） | `tdd` |
| TypeScript | TypeScript、tsconfig、型をつけて、型付け、any を消して | なし（書く役割が開く。画面なら `frontend`、API なら `backend` の手順の中から） | `typescript` |
| JavaScript | JavaScript、JSDoc、@ts-check、require を import に、CommonJS、engines、Node の版、strictTypeChecked、Zod | なし（書く役割が開く。画面なら `frontend`、API なら `backend` の手順の中から） | `typescript` |
| Python | Python、pyproject、型ヒント、mypy、pyright、ruff、Any を消して（Python の語と並ぶ「型をつけて」も、こちらだけに当てる） | なし（書く役割が開く。API なら `backend` の手順の中から） | `python` |
| シェルスクリプト | シェルスクリプト、bash、.sh、shellcheck（シェルの検査の道具）、sh-check、set -euo pipefail（「コマンド」の語だけでは当てない） | なし（書く役割が開く。CI の中のスクリプトなら `infra` の手順の中から） | `shell` |
| C | C 言語、C のコード、.c と .h のファイル名、CERT C、c-check、libFuzzer、LLVMFuzzerTestOneInput、ClusterFuzzLite、ファジングの入口（C++・.cpp・CERT C++ には当てない） | なし（書く役割が開く。API なら `backend` の手順の中から） | `c` |
| C++ | C++、.cpp、.hpp、Core Guidelines、cpp-check、make_unique、_GLIBCXX_ASSERTIONS、_LIBCPP_HARDENING_MODE（C と .h は `c`） | なし（書く役割が開く。API なら `backend` の手順の中から） | `cpp` |
| C# | C#、.cs、.csproj、Directory.Build.props、nullable 参照型、csharp-check、xUnit・NUnit・MSTest（ASP.NET Core と EF Core は `backend` も開く） | なし（書く役割が開く。API なら `backend` の手順の中から） | `csharp` |
| C# の Web とデータ | ASP.NET Core、Minimal API、EF Core、Entity Framework、DbContext、aspnet-check、efcore-check | バックエンド | `backend` |
| スキルの作り方 | スキルを足す、スキルを作る、新しいスキル、SKILL.md、検査のスクリプト、skill-author-check、check-skill | なし（取りまとめ役が開く。スキルの中身の決まりは、それぞれのスキルの手順の中から） | `skill-authoring` |
| React と Next.js の守り | Next.js、App Router、Server Action、use server、use client、server-only、dangerouslySetInnerHTML、NEXT_PUBLIC_、react-server-dom、react-next-check | フロントエンド | `frontend`（`skills/frontend/references/react-next.md`。書く前に `typescript` も開く） |
| Python の Web | FastAPI、Django、Pydantic、pydantic-settings、pyweb-check、ALLOWED_HOSTS、csrf_exempt | バックエンド | `backend`（`skills/backend/references/python-web.md`。書く前に `python` も開く） |
| GraphQL と gRPC | GraphQL、gRPC、.proto、Protocol Buffers、introspection、graphql-grpc-check、buf lint、buf breaking | バックエンド | `backend`（`skills/backend/references/graphql-grpc.md`） |
| 質問 | なぜ、仕組み、分からない、教えて | なし（秘書が答える） | `ja-professor` |
| 報告 | 完了報告、検証の記録 | なし（秘書が門で見る） | `verify` |
| 手順書 | 手順書、作業手順、手順をまとめて、やり方をまとめて | なし（秘書が書く。基盤や当番の手順なら、その役割にも問う） | `documents` |
| 運用設計 | 運用設計、運用設計書、運用項目、運用フロー、運用を決めて | なし（秘書が書く。基盤の運用ならインフラ、当番の運用なら SRE にも問う） | `documents` |
| 調査 | 調査報告、調査して、調べて、原因を探って、比較して | なし（秘書が書く。他の型にも当たれば、その役割が一次情報を出す） | `documents` |
| ポストモーテム | ポストモーテム、振り返り、事後分析、障害報告 | SRE（事実と時系列を出す。文書は秘書か SRE が `documents` の雛形で書く） | `documents` |
| 要件定義 | 要件定義、要件定義書、要件を決めて、要件をまとめて、要件を整理して | なし（秘書が書く。作る役割に問いを出す） | `documents` |
| 仕様書 | 仕様書、仕様にして、仕様を決めて、仕様を書いて | なし（秘書が書く。作る役割に問いを出す） | `documents` |
| チェックリスト | チェックリスト、確認リスト、チェック項目、チェック表 | なし（秘書が書く。`- [ ]` の 1 行 1 確認で、表にしない） | `documents` |
| データ分析 | データ・ログ・件数・売上・指標に続く「分析」「調査」「傾向」「推移」「内訳」、分析して、集計して | なし（秘書が書く。障害や性能など他の型にも当たれば、その役割がデータを出す。言い直しに続けて設計 5 行を同じ返答に出す。数の出どころが DB なら `skills/backend/references/existing-data.md` の調査の決まりに従う） | `documents` |
| README | README、リードミーを書いて | なし（取りまとめ役が書く。動かし方の命令は作る役割に確かめる） | `documents` |
| 変更の記録 | 変更の記録、CHANGELOG、変更履歴、リリースノート | なし（取りまとめ役が書く。版と変更の中身は作る役割が出す） | `documents` |
| 議事録 | 議事録、議事メモ、打ち合わせの記録 | なし（取りまとめ役が書く。依頼者が出た外の会議の記録。社内の会議録は `skills/secretary/templates/minutes.md`） | `documents` |
| キャッチアップ（作業の前にプロジェクトを掴むこと） | キャッチアップして、キャッチアップを更新して、キャッチアップをお願い。頼む形の文だけが当たる。地図を使うだけの依頼、打ち消し（していません、しないで）、済んだこと（してある）、後回し（始める前に）は当たらない | バックエンド（他の型の役割を足さない。専用のセッションで回し、ほかの依頼と混ぜない。依頼の文に承認の言葉（お願い、やって）があれば軽い道で進め、無ければ 1 行で聞き返す。DB の読み取りの許可は、キャッチアップの手順 1 で別に聞く） | `catchup` |

## 5. 振り分けの確かめ方

振り分け表は、依頼文 86 件の試験で保つ。期待が「当たり無し」の依頼文は、どの規則にも当たらないことを見る。`skills/secretary/evals/routing-cases.tsv` に依頼文と期待する役割を書き、`skills/secretary/evals/run.sh` が正答率を出す。目標は 95% 以上で、下回ったら規則を直す。期待の側を直すのは、期待が組織図（`.company/ORG.md`）の受け渡しと食い違っていたときだけにする。

| 手順 | 終わりの印 |
|---|---|
| 1. 依頼文を `route.sh` に渡し、役割・スキル・型・規模を見る | 出力の 4 行がある |
| 2. 外れていたら、規則の合図の言葉を足すか、単独の印を付ける | 同じ依頼文で当たる |
| 3. この表の同じ行を直す | 表と規則の役割が同じ |
| 4. `skills/secretary/evals/run.sh` を回す | 振り分けの正答率 95% 以上 |

## 付録: 出典

出典は、調査ブリーフの検証役が 2026-11-05 に本文を開いて確かめたものである。表の文言はその日の本文に基づく。

| # | 実践 | 出典 |
|---|---|---|
| 1 | 戻せる判断と戻せない判断で手続きを変える。戻せる判断に重い手続きを使うと、遅さと実験不足を生む | Amazon 2015 年の株主への手紙 https://www.sec.gov/Archives/edgar/data/1018724/000119312516530910/d168744dex991.htm |
| 2 | 努力の規模を依頼の複雑さで決める。単純な依頼に多数の補助 AI を出さない | Anthropic「How we built our multi-agent research system」 https://www.anthropic.com/engineering/built-multi-agent-research-system |
| 3 | 情報が 7 割そろったら決める。真の不一致は早く上に上げる | Amazon 2016 年の株主への手紙 https://www.aboutamazon.com/news/company-news/2016-letter-to-shareholders |
