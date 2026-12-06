# AI の機能の決まり

> **3 行でわかる要約**
> 1. LLM（大規模言語モデル）を使う機能の設計で守る決まりを、出どころつきで並べた資料です。
> 2. 数で測れる成功の線と評価の仕組みを先に決め、モデルは固定の版で指し、OWASP の 10 項目ごとに守りを書きます。
> 3. 「## AI の機能」の節は、設計書の中にも別の文書にも置けます。書いたら `scripts/llm-design-check.sh` を通してください。

## 用語

この節は、資料に出る言葉をまとめたもので、2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 成功の線 | 機能が出来たと言える数の線。品質・遅さ・費用で書く |
| 評価の問題 | 機能の出来を測るために集めた、入力と良い答えの組 |
| 端の例 | 空・とても長い・有害・あいまいなど、ふだんと違う入力 |
| AI の採点 | 別のモデルに答えを採点させるやり方 |
| RAG | 検索で集めた文書をモデルに渡し、それをもとに答えさせる作り |
| 固定の版 | 中身が変わらないモデルの ID。動く別名は、指す先が黙って変わる |
| 縮退の版 | モデルが使えないときや上限を超えたときに出す、AI を使わない動き |
| 印 | 信頼できない中身を囲む目印。モデルに、指示でなくデータだと分からせる |

## 成功の線と評価の決まり

この節は、作る前に決める数の決まりです。測れない目標のまま作ると、出来たかどうかを誰も言えないからです。

| 決まり | 出どころ |
|---|---|
| 成功の線を 3 つ以上、数で書く（品質、p95 の遅さ、1 要求の費用） | Anthropic の Define success criteria and build evaluations |
| 評価の問題は、実際の入力の分布か記録から取り、端の例の類を並べる | Anthropic と OpenAI の評価の文書 |
| AI に採点させるなら、試すモデルと別のモデルにし、答えの形を絞り、人の採点との一致を書く | 同上 |
| 指示・モデル・検索の変更のたびに CI で評価を回し、下がったら止める線を書く | OpenAI の Evaluation best practices |
| RAG は、忠実さ・文脈の適合率・文脈の再現率を 0〜1 の閾値で書く | RAGAS の文書 |

検査は、成功の線の行に品質と p95 と費用の 3 つがあり、どの線にも数があるかを見ます。端の例は、空・長い・有害・あいまいの 4 つの語を探します。AI の採点のモデルが、使うモデルの ID と同じなら落とします。

## モデルと中身の決まり

この節は、モデルの指し方と、モデルに渡す中身の決まりです。

| 決まり | 出どころ |
|---|---|
| モデルは固定の版の ID で指し、その版の引退の日と、上げるときの再評価の計画を書く | Anthropic の Model IDs and versioning |
| 信頼できない中身（検索した文書、ページ、メール、道具の出力）は、印を付けたデータとして渡し、システムの指示に入れない | Anthropic の注入への守りの文書、OWASP の LLM01 |

引退の日がまだ発表されていなければ、「未発表（確かめる日: YYYY-MM-DD）」と書きます。確かめる日に、提供元の文書を読み直します。

## 道具と量の決まり

この節は、モデルに持たせる力の決まりで、持たせすぎと使わせすぎを防ぎます。

| 決まり | 出どころ |
|---|---|
| 道具ごとに、読むか書くか・資格の範囲・人の確かめが要る操作を表にする。シェルと任意の URL の道具は理由を書く | OWASP の LLM06 |
| 入力の大きさ・出力の上限・時間の上限・利用者ごとの回数と量・縮退の版を書く | OWASP の LLM10 |

書く道具には、人の確かめを「要る」か「要らない（理由）」で書きます。資格の範囲は、使う利用者の資格より広くしません。

## 画面と脅威の決まり

この節は、利用者に見せる物と、脅威の数え方の決まりです。

| 決まり | 出どころ |
|---|---|
| できることと限界、出どころの見せ方、利用者の直し方、モデルが変わったときの知らせを、画面の設計に書く | Microsoft の Guidelines for Human-AI Interaction、Google の People + AI Guidebook（要約） |
| 脅威の節で、OWASP の LLM Top 10（2025）の 10 項目ごとに当てはまるかと守りを書く | OWASP Top 10 for LLM Applications 2025 |

10 項目は次のとおりで、当てはまらない項目にも理由を書きます。

| 番号 | 項目 | 原題 |
|---|---|---|
| LLM01 | 指示の注入 | Prompt Injection |
| LLM02 | 機微な情報の漏れ | Sensitive Information Disclosure |
| LLM03 | 部品の供給網 | Supply Chain |
| LLM04 | データとモデルの汚染 | Data and Model Poisoning |
| LLM05 | 出力の扱いの不備 | Improper Output Handling |
| LLM06 | 過ぎた権限 | Excessive Agency |
| LLM07 | システムの指示の漏れ | System Prompt Leakage |
| LLM08 | ベクトルと埋め込みの弱さ | Vector and Embedding Weaknesses |
| LLM09 | 誤った情報 | Misinformation |
| LLM10 | 際限の無い消費 | Unbounded Consumption |

系全体の STRIDE と信頼の境界は、security の脅威モデル（`skills/security/references/threat-modeling.md`）が数えます。この節は LLM01〜LLM10 だけを数え、脅威モデルからは番号で指されます。

## llm-design-check が落とす物

この節は検査の決まりの名前と落とす物の対応で、FAIL の行の角括弧にこの名前が出ます。

| 決まり | 落とす物 |
|---|---|
| 必須の節、穴埋め | 「## AI の機能」の節か 9 つの小節の欠け、埋めていない欄 |
| 成功の線 | 3 つ未満、品質・p95・費用の欠け、数の無い線、空の測り方 |
| 評価の問題、端の例 | 記録か実際の入力から取らない問題、数の無い問題の数、4 つの類の欠け |
| AI の採点 | 試すモデルと同じ採点のモデル、答えの形の欠け、数の無い人との一致 |
| CI の評価 | 変更のたびに CI で回すと書かない回す時、数の無い止める線 |
| RAG | 0〜1 の外の閾値（「使わない（理由）」なら見ない） |
| 版の固定 | latest の別名、固定の版と書かない指し方、日付の無い引退の日、再評価の計画の欠け |
| 信頼できない中身 | 印を付けない渡し方、システムの指示に入れる書き方 |
| 道具 | 読む・書くの外、空の資格の範囲、書く道具の人の確かめの欠け、理由の無いシェルと任意の URL |
| 量の上限、画面 | 5 つの上限の数の欠け、縮退の版の欠け、画面の 4 項目の欠け |
| 脅威 | 10 項目の欠け、当てはまるかの答えの外、空の守り |

検査で見えない判断の質は、査読役が見ます。評価の問題が本当の利用を写しているかや、資格の範囲の広さは、`skills/reviewer/references/checklist.md` の行にあります。

## 調べ方の限り

この節は、確かめきれなかった資料の扱いです。

要約だけで読んだ資料は 3 つで、どれの数も決まりに入れていません。NIST の AI RMF（AI のリスクの管理の枠組み）と生成 AI のプロファイル、Google の People + AI Guidebook です。

## 出典

決まりの根拠にした資料で、参照日はどれも 2026-12-01 です。

| 資料 | 使った所 |
|---|---|
| Anthropic の Define success criteria and build evaluations（<https://platform.claude.com/docs/en/test-and-evaluate/define-success>） | 成功の線、評価の問題、AI の採点 |
| Anthropic の注入への守りとモデルの ID と版の文書 | 印を付けて渡す、固定の版、引退の日 |
| OpenAI の Evaluation best practices（<https://developers.openai.com/api/docs/guides/evaluation-best-practices>） | 評価の問題、CI で回す、止める線 |
| RAGAS の評価の値（<https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/>） | 忠実さ、文脈の適合率、文脈の再現率 |
| OWASP Top 10 for LLM Applications 2025（<https://genai.owasp.org/llm-top-10/>） | 10 項目、LLM01・LLM06・LLM10 |
| Microsoft の Guidelines for Human-AI Interaction（<https://www.microsoft.com/en-us/research/blog/guidelines-for-human-ai-interaction-design/>） | 画面での見せ方 |
| Google の People + AI Guidebook（<https://pair.withgoogle.com/guidebook/>） | 画面での見せ方（要約だけ読んだ） |
| NIST AI 100-1 と AI 600-1 | 調べ方の限り（要約だけ読んだ） |
