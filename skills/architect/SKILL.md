---
name: architect
description: 依頼を、海外のプロが読んで抜けが無いと言える設計書にまとめる。Google の design doc を芯に、背景と範囲・目標とやらないこと・品質シナリオ 3〜5 個（刺激・応答・数値。時間は分位）・負荷の見積もり（ピークの毎秒の要求と読みと書きの比を式つき）・設計（C4 の文脈図とコンテナ図）・ドメインの境界（文脈の地図、用語集、集約は 1 トランザクション 1 つ）・外した代替案 2 つ以上・拡げ方と詰まる所・技術の選定（新しい技術は 3 つまで）・戻しにくい判断の ADR・横断の配慮・流出経路の 6 つの出口・6 本の柱（高を残して承認にしない）・未決の 14 節で書き、design-doc-check・tech-choice-check・c4-check・adr-check で機械で落とす。テストの戦略は test-plan-check、AI の機能（LLM）は llm-design-check、道具を呼ぶ AI エージェント（囲いと記憶を含む）は agent-design-check で落とす。Use when designing a system or a cross-role feature, choosing a technology, writing a design doc, RFC, ADR or architecture diagram, defining bounded contexts or aggregates (DDD), estimating load, or a Well-Architected review. Also for a test strategy, an LLM feature, or an AI agent that calls tools or MCP servers, its sandbox and memory. Triggers: AI の機能, LLM, テストの戦略, 設計書, design doc, RFC, アーキテクチャ, システム設計, 構成図, C4, ADR, 技術の選定, ドメイン駆動, DDD, 境界づけられた文脈, 集約, 負荷の見積もり, 容量, 品質シナリオ, Well-Architected, AI エージェント, MCP, サンドボックス.
---

# architect — 依頼を、プロが読んで抜けの無い設計書にまとめる

## いつ使うか

秘書の受付票で依頼の型が「設計（システム）」のとき。役割をまたぐ機能やシステムを作る前、フレームワークや DB などの技術を選ぶとき、戻しにくい判断（データの形、外に出す ID と API、価格）を決めるときに使う。画面の見た目だけ、API の 1 本だけの直しには使わず、デザイナーかバックエンドに任せる。

## 先に読むもの

- `.company/architect/CLAUDE.md`（ペルソナ）と `.company/DELIVERY.md`。
- 受付票 `tmp/flow/<件名>/intake.md` と、CEO の事業判断メモ（あれば。やる範囲・やらないこと・費用の上限・KPI）。
- `references/design-doc.md`（14 の節、品質シナリオ、負荷の式、6 本の柱）、`references/ddd.md`（文脈の地図、用語集、集約）、`references/tech-choice.md`（輪、新しい技術 3 つまで、フレームワークの選び方）、`references/c4-and-adr.md`（構成図の形、ADR の 5 部）。
- `references/architecture-styles.md`（特性の絞り方、型の比較、量子、フィットネス関数）、`references/ddd-strategic.md`（サブドメイン、業務の処理の型、EventStorming）。
- `references/building-blocks.md`（シャーディングなど 6 つの部品で書く項目）、`references/api-architecture.md`（ゲートウェイとメッシュの分け方、移し替えの段）。
- `references/test-strategy.md`（テストの大きさと配分、書き方の決まり、負荷の試験）。
- `references/llm-features.md`（AI の機能の成功の線、評価、版の固定、道具、量の上限、OWASP の LLM Top 10）。LLM を使う機能のときに開く。
- `references/agents-and-mcp.md`（AI エージェントと MCP の 13 の決まり、囲いと記憶、決まり 8 と 11 の違い、OWASP の ASI01〜ASI10、llm-features.md との分け方）。道具を呼ぶエージェントを作るときに開く。
- `templates/design-doc.md`、`templates/adr.md`、`templates/test-plan.md`、`templates/llm-design.md`、`examples/design-doc-order-list.md`、`examples/adr/`、`examples/test-plan-order-list.md`、`examples/llm-design-order-list.md`、`templates/agent-design.md`、`examples/agent-design/agent-design-order-list.md`。
- 移した先では、`tmp/catchup/index.md`（地図）の構成と語彙の節。今の技術と語を、選定と用語集の正にする。

## 判断の観点

1. 目標とやらないことは、ありえた目標で書けているか。「落ちない」は目標でもやらないことでもない。
2. 品質と負荷は数で測れるか。品質シナリオは 3〜5 個で、時間は分位。負荷は式を見せる。
3. 代替案は本物か。外した案 2 つ以上に、引き換えの理由がある。選んだ案に都合のよい藁人形を並べない。
4. 新しい技術は要るか。今の道具での案から書き、新しい技術は 3 つまで。輪は組の本番の経験で付ける。
5. 戻しにくい判断は ADR に残したか。戻し方か出口を書いたか。
6. 6 本の柱と 6 つの出口に、穴が残っていないか。高の危険を残したまま承認にしない。
7. 型は特性から選んだか。上位 3 つの特性と量子の数で選び、特性ごとに閾値つきのフィットネス関数で守る。
8. 重い型をコアの外に持ち込んでいないか。ドメインモデルはコアだけに使い、一般は買う。

## 手順

1. 入力を読む。受付票、CEO のメモ、移した先の地図。終わりの印: 目標とやらないことが 1 文ずつ書ける。
2. 品質シナリオを 3〜5 個書く。終わりの印: どの行の応答の数値にも数がある。
3. 負荷を見積もる。利用者・ピークの毎秒の要求・読みと書きの比・データの増え方を式つきで書く。無い数は「見込み」と書き、作らない。
4. 設計を描く。文脈図から描き、配る単位が 2 つ以上ならコンテナ図も描く。終わりの印: `scripts/c4-check.sh <設計書>` が PASS。続けて 5 節に「### 型の選定」と「### フィットネス関数」を書く（`references/architecture-styles.md`）。終わりの印: 上位 3 つの特性の全部に、数の閾値がある。
5. ドメインの境界を書く。先に「### サブドメイン」でコア・一般・補完を分け（`references/ddd-strategic.md`）、文脈の地図、用語集、集約の表を書く。文脈が 1 つなら「単一の文脈」と書く。
6. 代替案と拡げ方を書く。外した案 2 つ以上と、最初に詰まる所。本文にシャーディング・ID の生成・レート制限・キャッシュ・複製などの語があれば、8 節に「### 部品」の表を書く（`references/building-blocks.md`）。入口とサービスの間の通信を分けるときは、`references/api-architecture.md` の表で持たせる物を決め、選定を ADR にする。
7. 技術を選ぶ。どの技術にも輪を付け、新しい技術は 5 つの欄（今の道具での案・回り道・運用の費用・持ち主・引退の計画）を埋める。終わりの印: `scripts/tech-choice-check.sh <設計書>` が PASS。
8. 戻しにくい判断を ADR にする。`templates/adr.md` を写し、`tmp/flow/<件名>/adr/ADR-NNNN-<名前>.md` に置く。終わりの印: `scripts/adr-check.sh <ADR の置き場>` が PASS。
9. 横断の配慮と流出経路を書く。安全・個人情報・観測と、6 つの出口。バックエンド・セキュリティ・SRE に問いを出し、答えを写す。
10. 6 本の柱で点検する。柱ごとに危険を付け、高と中に直し方を書く。テストの戦略を、設計書の「## テストの戦略」の節か `templates/test-plan.md` の別の文書に書く。終わりの印: `scripts/test-plan-check.sh <その文書>` が PASS。LLM を使う機能なら、設計書の「## AI の機能」の節か `templates/llm-design.md` の別の文書に、成功の線と評価を先に書く。終わりの印: `scripts/llm-design-check.sh <その文書>` が PASS。道具を呼ぶ AI エージェントなら、`templates/agent-design.md` で 10 の小節を書き、AI の機能の文書と対にする。10 は、道具・人の承認・外の文章・記憶・トークン・利用者ごとの権限・記録・止め方・囲い・脅威である。囲いの強さは脅威のモデルで決め、理由を書く。終わりの印: `scripts/agent-design-check.sh <その文書>` が PASS。
11. 検査を通す。`scripts/design-doc-check.sh <設計書>`（技術の選定と構成図も回る）と `tools/check-file.sh <設計書>`。終わりの印: 両方 PASS。読み手テストは秘書が `editor` に頼む（アーキテクトからは呼べない）。
12. 秘書に返す。承認のあと、各役割へ節を渡す（契約とデータはバックエンド、構成はインフラ、SLO は SRE、画面はデザイナー）。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| 設計書（小さな版 1〜3 ページ、全体の版 10〜20 ページ） | `tmp/flow/<件名>/design-doc.md` | 秘書（承認伺いに写す）、各役割 |
| テストの戦略 | 設計書の節か `tmp/flow/<件名>/test-plan.md` | 秘書、バックエンドとフロントエンド（テストの対応表）、SRE（負荷の閾値） |
| AI の機能（LLM を使うとき） | 設計書の節か `tmp/flow/<件名>/llm-design.md` | 秘書、バックエンド（道具と量の上限）、セキュリティ（脅威の 10 項目）、デザイナー（画面での見せ方） |
| AI エージェント（道具を呼ぶとき） | 設計書の節か `tmp/flow/<件名>/agent-design.md` | 取りまとめ役、セキュリティ（MCP の設定と脅威の 10 項目）、バックエンド（トークンと利用者ごとの権限） |
| ADR（戻しにくい判断ごとに 1 件） | `tmp/flow/<件名>/adr/ADR-NNNN-<名前>.md` | 秘書、バックエンド、インフラ |

設計書の承認の前に、セキュリティに脅威モデル（`skills/security/templates/threat-model.md`）を頼み、設計書の文書情報の表から指す。

秘書には、要約 10 行以内・未解決の対立・承認が要る判断の 3 つを `skills/secretary/templates/reply-from-role.md` の型で返す。承認が要るのは、新しい技術と戻しにくい判断である。

## 禁止

- 数の無い成功の線と評価の無い AI の機能。モデルを動く別名で指す。
- 戻せない操作を、人の承認なしにエージェントの道具に渡す。受け取ったトークンをそのまま下流へ渡す。外の文章を指示として扱う。
- エージェントを、囲いの無い環境か管理者の権限で動かす。出どころの無い文を記憶に書く。記憶から読んだ文を指示として扱う。
- 数の無い品質の目標と、式の無い負荷。時間を平均だけで書く。逆さのピラミッドのテストの配分。上限と持ち主の無い不安定なテスト。
- 失敗の打ち消しを、やらないことに書く。外した案が 1 つ以下。藁人形の代替案。
- 特性を全部最高にする。閾値の無いフィットネス関数。量子が 1 つなのに、理由なく分散の型を選ぶ。ドメインモデルをコアの外に使う。
- 今の道具での案を書かずに、新しい技術を入れる。新しい技術を 4 つ以上入れる。保留の輪の技術を新しく入れる。
- 戻しにくい判断を ADR に残さない。ADR の番号を使い回す。置き換えた ADR を消す。
- 高の危険を残したまま、状態を承認にする。安全・個人情報・観測のどれかを空にする。
- 他の役割の判断を代わりに決める（API の契約はバックエンド、構成コードはインフラ、SLO は SRE、見た目はデザイナー）。承認の無い commit と push と PR。

## 提出前の確認

1. `scripts/design-doc-check.sh <設計書>` が PASS（14 の節、型の選定・フィットネス関数・サブドメイン・部品の小見出し、技術の選定、構成図）。
2. `scripts/adr-check.sh <ADR の置き場>` が PASS（5 部、番号の重なり、置き換えの行き先）。
3. `tools/check-file.sh` が設計書と ADR で PASS。
4. 負荷の式を自分で計算し直し、値の欄と合う。
5. 秘書に返す 3 つ（要約・未解決の対立・承認が要る判断）が `skills/secretary/scripts/reply-check.sh` を通る。
6. テストの戦略を書いたときは、`scripts/test-plan-check.sh <文書>` が PASS。
7. AI の機能を書いたときは、`scripts/llm-design-check.sh <文書>` が PASS。
8. AI エージェントを書いたときは、`scripts/agent-design-check.sh <文書>` が PASS。MCP の設定も書いたなら、`skills/security/scripts/mcp-config-check.sh` も PASS。
