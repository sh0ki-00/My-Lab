# 設計書の決まり: 節・品質シナリオ・負荷・6 本の柱

> **3 行でわかる要約**
> 1. 設計書の 14 の節と、節ごとに機械で見る決まりを、出どころつきで並べた文書です。
> 2. 型は Google の design doc を芯にし、ほかの出どころから 3 つを足しました。arc42 の品質シナリオ、System Design Primer の負荷の式、Well-Architected の 6 本の柱です。
> 3. 数の線のうち出典の無いものは「社内の決め」と書きます。検査は `scripts/design-doc-check.sh` です。

## 1. 節の並び

設計書は 14 の節を持ちます。小さな設計は 1〜3 ページの小さな版でよく、節は 1 行ずつでも構いません。

| 節 | 中身 | 出どころ |
|---|---|---|
| 1 背景と範囲 | 要望ではなく事実。扱う範囲と扱わない範囲 | Google の design doc |
| 2 目標とやらないこと | やらないことは、ありえた目標をわざと外したもの | 同上 |
| 3 品質シナリオ | 3〜5 個。刺激・環境・応答・応答の数値 | arc42 の 1 節と 10 節 |
| 4 負荷の見積もり | 利用者・ピークの毎秒の要求・読みと書きの比・データの増え方を式つきで | System Design Primer の手順 1 |
| 5 設計 | 全体の 2〜3 文、文脈図、配る単位が 2 つ以上ならコンテナ図、API の素描、データの置き方、型の選定、フィットネス関数 | Google の design doc、C4、`references/architecture-styles.md` |
| 6 ドメインの境界 | サブドメイン、文脈の地図、用語集、集約 | `references/ddd-strategic.md`、`references/ddd.md` |
| 7 代替案 | 外した案 2 つ以上と引き換え | Google の design doc、MADR |
| 8 拡げ方と詰まる所 | 最初に詰まる所と、対策の引き換え。本文に部品の語があれば部品の表 | System Design Primer の手順 4、`references/building-blocks.md` |
| 9 技術の選定 | 輪と、新しい技術 3 つまで | `references/tech-choice.md` |
| 10 戻しにくい判断 | 戻し方か出口と ADR | Fowler「Who Needs an Architect?」、AWS Well-Architected |
| 11 横断の配慮 | 安全・個人情報・観測は必ず | Google の design doc |
| 12 流出経路 | 6 つの出口 | `skills/backend/references/authz-and-exfil.md` |
| 13 6 本の柱 | 運用・安全・信頼性・性能・費用・持続の危険 | AWS と Google Cloud の Well-Architected |
| 14 未決 | 決め方と期限 | Oxide の RFD、HashiCorp の RFC |

型の選定などの 4 つの小見出しは、14 の節の番号を変えずに、5 節・6 節・8 節の中へ足しました。表題の下の表には、状態・著者・承認者・査読の場・大きさ・配る単位を置きます。状態は提案・議論中・承認・却下・置き換えの 5 つで、Oxide の RFD の状態を 5 つに絞った社内の決めです。

## 2. やらないこと

やらないことの節は、目標の裏返しではありません。「落ちない」「遅くならない」は失敗の打ち消しで、どの設計にも当てはまるので、やらないことに書きません。書くのは、出してもおかしくない目標を、わざと外したものです。

| 良い例 | 悪い例 |
|---|---|
| 全文検索（絞り込みで足りる。要るようになったら別の設計書） | 障害を起こさない |
| 他社の倉庫の在庫の表示（別の文脈の持ち物） | 遅くならない |

## 3. 品質シナリオ

品質の目標は 3〜5 個に絞り、測れる形で書きます。arc42 の 1 節のとおり、目標が多いと、どれも守れなくなるからです。

| 欄 | 書くこと | 例 |
|---|---|---|
| 刺激 | 何が起きたら | 担当が一覧を開く |
| 環境 | どんな時に | ピークの時間帯 |
| 応答 | どう応えるか | 最初のページを返す |
| 応答の数値 | 測れる線 | p99 300ms 以内 |

時間は p99（遅い方から 1% の所の値）などの分位で書き、平均だけで書きません。DDIA の 1 章と Google SRE の本のとおり、平均は遅い少数の利用者を隠すからです。

## 4. 負荷の見積もり

負荷は数で書き、計算の式を見せます。式が無いと、読み手は数を確かめられません。

| 項目 | 式の例 |
|---|---|
| 利用者の数 | 名簿の人数、契約の数 |
| ピークの毎秒の要求 | 人 × 回／分 ÷ 60 |
| 読みと書きの比 | 記録の実測。無ければ見込みと書く |
| データの増え方 | 1 日の件数 × 30 日 |

遅さの目安は System Design Primer にあります。同じデータセンターの中の往復は 500µs、カリフォルニアとオランダの往復は 150ms です。遠い所を呼ぶ設計は、この数で遅さの下限を見積もります。

## 5. 6 本の柱

6 本の柱は、AWS と Google Cloud の Well-Architected の点検の観点です。柱ごとに見立てと危険を書き、高と中には直し方を書きます。

| 柱 | 問い |
|---|---|
| 運用 | 壊れたときに、手順書どおりに戻せるか |
| 安全 | 認可を資源ごとに見ているか。秘密を置き場に置いているか |
| 信頼性 | 1 台が止まったら何が止まるか |
| 性能 | 負荷の見積もりの山で、品質シナリオの数値を守れるか |
| 費用 | 月の額の幅と、増える条件 |
| 持続 | 使わない時に資源を止められるか |

AWS の見直しの考えでは、点検は監査ではなく会話です。高の危険が残ったまま、状態を承認にしません。これは社内の決めで、検査が落とします。

## 出典

参照日はすべて 2026-12-01 です。

| 出典 | 使った所 |
|---|---|
| [Design Docs at Google（Malte Ubl）](https://www.industrialempathy.com/posts/design-docs-at-google/) | 節、やらないこと、代替案、横断の配慮、長さ |
| [arc42](https://docs.arc42.org/home/) | 品質シナリオ |
| [The System Design Primer](https://github.com/donnemartin/system-design-primer) | 負荷の手順、遅さの目安 |
| Designing Data-Intensive Applications の 1 章（Kleppmann、要約で読んだ） | 分位で書く |
| [AWS Well-Architected Framework](https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html)、[Google Cloud Architecture Framework](https://docs.cloud.google.com/architecture/framework) | 6 本の柱、見直しの考え |
| [RFD 1（Oxide）](https://www.oxide.computer/blog/rfd-1-requests-for-discussion)、[Writing practices and culture（HashiCorp）](https://www.hashicorp.com/how-hashicorp-works/articles/writing-practices-and-culture) | 状態、承認者、査読の場 |
| [Who Needs an Architect?（Fowler）](https://martinfowler.com/ieeeSoftware/whoNeedsArchitect.pdf) | 戻しにくい判断 |
