# リリースの仕方の決まり

> **3 行でわかる要約**
> 1. コードをまとめてから本番へ広げるまでの決まりを、出どころつきで並べた資料です。
> 2. main へ毎日まとめ、成果物は 1 回だけ作って同じ物を進めます。カナリアと段ごとの合否で広げ、外れたら自動で戻します。
> 3. 計画は `templates/release-plan.md` から書き、`scripts/release-plan-check.sh` を通してください。

## 用語

この節は資料に出る言葉をまとめたもので、2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 成果物 | ビルドで作った、配る物（コンテナのイメージなど） |
| 機能フラグ | コードを配ったまま、機能を出すか隠すかを切り替える設定 |
| カナリア | 一部の利用者にだけ先に新しい版を配り、問題が無いかを見るやり方 |
| 比べる組 | カナリアと同じ時間に、旧い版で同じ量を受ける組。時間帯の差を消すために置く |
| スモークテスト | 配った直後に、主な道が動くかだけを短く確かめるテスト |

## ブランチと成果物の決まり

この節は、コードのまとめ方と、配る物の作り方の決まりです。

| 決まり | 出どころ |
|---|---|
| main へ 1 日 1 回以上まとめ、生きているブランチは 3 本まで。凍結の期間を置かない | DORA の trunk-based development、trunkbaseddevelopment.com |
| 成果物は 1 回だけ作り、同じ物を各環境へ進める | DORA の deployment automation |
| 環境ごとの設定は成果物の外に置く | DORA の deployment automation、The Twelve-Factor App の III |
| ビルドは道具の版を固定し、同じ版から同じ物ができる | Google SRE の本の Release Engineering |

## 機能フラグの決まり

この節は、機能フラグの決まりです。フラグは増えるほど試す組み合わせが増えるので、期限と消す作業を先に決めます。

| 決まり | 出どころ |
|---|---|
| フラグごとに、種類（リリース・試行・運用・権限）・持ち主・期限・消す作業を書く | Pete Hodgson「Feature Toggles」（martinfowler.com） |
| フラグを全部切った状態も試す | 同上 |

## カナリアと広げ方の決まり

この節は、新しい版を一部から全部へ広げる決まりです。人の判断ではなく、数の合否で進めて戻します。

| 決まり | 出どころ |
|---|---|
| カナリアは対象と時間を書く。時間は少なくとも 1 回の仕事の単位で、混む時間帯を含める | SRE Workbook の Canarying Releases |
| 見る値は SLI（利用者に約束した数値の測り方）から選び、12 個ほどまでにする | 同上 |
| 同じ時間に走る比べる組を置き、カナリアは同時に 1 つだけ回す | 同上 |
| 広げ方は段ごとの合否の数と失敗の上限で自動にし、外れたら自動で戻す | Argo Rollouts の analysis、Flagger の文書 |
| デプロイのあとに、毎回スモークテストを回す | DORA の continuous delivery |
| 移行は版の付いたスクリプトで自動に流し、アプリとは別に出す。足すのが先で、消すのは別のリリース | DORA の database change management、backend の移行の決まり |

## release-plan-check が落とす物

この節は検査の決まりの名前と落とす物の対応で、FAIL の行の角括弧にこの名前が出ます。

| 決まり | 落とす物 |
|---|---|
| 必須の節、穴埋め | 6 つの節の欠け、埋めていない欄 |
| ブランチ | 1 日 1 回に満たない頻度、3 本を超えるブランチ、凍結の期間 |
| 成果物 | 環境ごとの作り直し、成果物の中の設定、固定していない道具の版 |
| フラグ | 4 つの外の種類、持ち主・日付の期限・消す作業の欠け、全部切った試験の欠け |
| カナリア | 対象の欠け、混む時間帯を含まない時間、12 個を超える見る値、同じ時間でない比べる組、2 つ以上のカナリア |
| 広げ方、自動の戻し | 100% で終わらない段、合否の数と失敗の上限の欠け、自動で戻す決めの欠け |
| スモーク、移行 | 毎回のスモークテストの欠け、足すのが先で消すのは別のリリースの欠け |

## 出典

決まりの根拠にした資料で、参照日はどれも 2026-12-01 です。

| 資料 | 使った所 |
|---|---|
| DORA の capabilities（<https://dora.dev/capabilities/trunk-based-development/>） | trunk-based development、continuous delivery、deployment automation、database change management |
| trunkbaseddevelopment.com（<https://trunkbaseddevelopment.com/>） | 短いブランチと毎日のまとめ |
| The Twelve-Factor App（<https://12factor.net/>） | 設定を成果物の外に置く（III） |
| Google SRE の本の Release Engineering（<https://sre.google/sre-book/release-engineering/>） | 道具の版の固定、同じ版から同じ物 |
| SRE Workbook の Canarying Releases（<https://sre.google/workbook/canarying-releases/>） | カナリアの対象・時間・見る値・比べる組 |
| Feature Toggles（<https://martinfowler.com/articles/feature-toggles.html>） | フラグの種類、期限と消す作業、全部切った試験 |
| Argo Rollouts の analysis（<https://argo-rollouts.readthedocs.io/en/stable/features/analysis/>）と Flagger（<https://docs.flagger.app/usage/how-it-works>） | 段ごとの合否、自動の戻し |
