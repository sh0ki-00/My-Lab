# コンテナと配る基盤の決まり

> **3 行でわかる要約**
> 1. Dockerfile と Kubernetes の設定で守る決まりを、出どころつきで並べた資料です。
> 2. `scripts/container-check.sh` が 16 の規則（CTR-001〜016）で落とし、番号・重さ・直し方を出します。
> 3. イメージと配る設定を書く前と、FAIL を直すときに開いてください。

## 用語

この節は、資料に出る言葉をまとめたもので、2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| イメージ | コンテナの中身を固めた物。Dockerfile から作る |
| 段 | Dockerfile の FROM から次の FROM までの区切り。作る段と動かす段に分ける |
| ダイジェスト | イメージの中身から計算した sha256 の値。同じ値なら中身も同じ |
| 確かめ（probe） | Kubernetes がコンテナに定期的に送る問い。受け付け・起動・生きているかの 3 つがある |
| Pod Security Standards | Kubernetes の Pod の守りの段。restricted が最も固い |
| 猶予 | 止める合図から強制の停止までの秒（terminationGracePeriodSeconds） |
| 中断の予算 | 保守で同時に止めてよい Pod の数（PodDisruptionBudget） |

## Dockerfile の決まり

この節は、イメージの作り方の決まりで、番号は container-check の規則の番号です。

| 番号 | 決まり | 出どころ |
|---|---|---|
| CTR-001 | 作る段と動かす段に分け、最後の段は COPY --from で受け取る。最後の段に作る道具を入れない | Docker の Building best practices、LearnKube |
| CTR-002 | 元のイメージは sha256 で固定する。latest と版の無い名前を使わない | Docker の Building best practices |
| CTR-003 | 固定した元のイメージを上げる仕組み（Dependabot か Renovate）を置く | Docker の Building best practices |
| CTR-004 | `.dockerignore` で .git と .env を外す | Docker の文書 |
| CTR-005 | 最後の段は数の UID の利用者で動かす。0（root）にしない | Docker の文書、Pod Security Standards |
| CTR-006 | 秘密を ENV と ARG と COPY に入れない | Docker の文書、The Twelve-Factor App |
| CTR-007 | ENTRYPOINT と CMD は JSON の形で書き、包むスクリプトは `exec "$@"` で終える | Docker の文書 |

固定と更新は組で置きます。固定だけでは古い穴が残り、更新だけでは中身が黙って変わるからです。sha256 の値は、`docker buildx imagetools inspect` で取った値を書きます。

## Kubernetes の決まり

この節は、配る設定の決まりです。見るのは、Deployment や Job など 7 つの種類の Pod の中です。

| 番号 | 決まり | 出どころ |
|---|---|---|
| CTR-008 | どのコンテナにも CPU とメモリの要求と、メモリの上限を置く | Kubernetes の文書、LearnKube |
| CTR-009 | 動き続けるコンテナに、受け付けの確かめ（readinessProbe）を置く | Kubernetes の文書、LearnKube |
| CTR-010 | 起動の確かめ（startupProbe）の上限は、実測の起動の秒より長くする | Kubernetes の文書 |
| CTR-011 | 生きているかの確かめ（livenessProbe）は、DB や下流を呼ばない | 現場の慣行 |
| CTR-012 | Pod は restricted に合わせる | Pod Security Standards |
| CTR-013 | root のファイルは読み取り専用にする（推奨） | NSA と CISA の Kubernetes Hardening Guide（要約） |
| CTR-014 | preStop の秒と処理の吐き出しの秒の和を、猶予より短くする | Kubernetes の Pod termination |
| CTR-015 | 複製が 2 つ以上なら中断の予算を置き、片方の値だけを書く | Kubernetes の文書 |
| CTR-016 | コンテナの image に版か sha256 を書く | LearnKube |

CTR-011 の出どころは、Kubernetes の文書の本文では確かめていません。生きているかの確かめで DB を見ると、DB の停止だけで全部の Pod が再起動を繰り返すからです。そこで重さを MEDIUM にしています。CTR-013 は推奨なので、FAIL にせず WARN を出します。

CPU の上限は求めません。上限を超えると処理が絞られ、遅さの原因になるからです。決まりにした数は、猶予の既定の 30 秒だけです。確かめの既定の値は、本文で確かめたのが timeoutSeconds の 1 秒だけなので、数の決まりにしていません。

## restricted で見る項目

この節は、CTR-012 が見る項目で、どれか 1 つでも外れたら落とします。

| 項目 | 求める値 |
|---|---|
| runAsNonRoot | Pod かコンテナで true |
| runAsUser | 0 でない |
| allowPrivilegeEscalation | どのコンテナでも false |
| capabilities | drop に ALL。add は NET_BIND_SERVICE だけ |
| seccompProfile.type | RuntimeDefault か Localhost |
| privileged | true にしない |
| hostNetwork、hostPID、hostIPC | true にしない |
| hostPort | 使わない |
| volume の型 | configMap、csi、downwardAPI、emptyDir、ephemeral、persistentVolumeClaim、projected、secret だけ |

## 注記で書く秒

この節は、設定に書く 2 つの秒の決まりで、どちらも Pod の注記（annotations）に文字で書きます。

| 注記 | 書く値 | 使う規則 |
|---|---|---|
| 「container-check/drain-seconds」 | 止める合図のあと、受けた処理を吐き出し終えるまでの秒 | CTR-014 |
| 「container-check/startup-measured-seconds」 | 手元か検証環境で測った、起動して受け付けられるまでの秒 | CTR-010 |

吐き出しの秒は、負荷の試験の最中に止める合図を送って測ります。起動の秒は何回か測り、遅い方の値を書きます。起動の確かめの上限は、failureThreshold と periodSeconds の積です。

## 更新の仕組みの探し方

この節は、CTR-003 が更新の設定を探す順で、見つけた最初の設定で判定します。

1. `--updates <dependabot.yml>` を渡したときは、その設定を読みます。directory は、検査に渡したディレクトリからの位置として読みます。
2. Dockerfile のディレクトリから上へ、.git のある所まで 「.github/dependabot.yml」 を探します。directory は、.github の親からの位置として読みます。
3. 同じ道で 「renovate.json」 などの Renovate の設定があれば、それで足ります。

Dependabot の設定は、package-ecosystem が docker の物だけを数えます。directory か directories が、その Dockerfile のディレクトリを含む必要があります。

## 例外の書き方

この節は、規則を外すときの決まりで、iac-scan と同じ形です。

そのファイルの中に `# container-check:allow CTR-0NN <理由>` と書き、YAML ではその文書の中に書きます。理由の無い例外は、[例外の理由] で落とします。例外の数は、設計書の横断事項の節に書きます。

## 見本と試験

この節は、完成例と負例と試験の置き場で、規則を足したら 3 つを同時に足します。

| 物 | 置き場 |
|---|---|
| 完成例（Dockerfile、.dockerignore、包むスクリプト、配る設定、更新の設定） | `examples/container-order-list/` |
| 負例（.in を外して写してから見る。image-recipe.in は Dockerfile に写す） | `evals/fixtures/bad-container/` |
| 試験 | `evals/run.sh` の 18〜20 番、`scripts/container-check.sh --selftest` |

完成例の値は、sha256 も版も架空です。verify-all の trivy（外の構成の検査）も、完成例を HIGH 以上 0 件で通します。

## 出典

この節は、決まりの根拠にした資料で、参照日はどれも 2026-12-01 です。

| 資料 | 使った所 |
|---|---|
| Docker の Building best practices（<https://docs.docker.com/build/building/best-practices/>） | 段の分け方、元のイメージの固定と更新、.dockerignore、USER、JSON の形 |
| The Twelve-Factor App（<https://12factor.net/>） | 設定と秘密を環境から渡す |
| Kubernetes の Pod Security Standards（<https://kubernetes.io/docs/concepts/security/pod-security-standards/>） | restricted の項目 |
| Kubernetes の文書（Pod termination、probe、資源、PodDisruptionBudget） | 猶予の 30 秒、確かめ、資源、中断の予算 |
| Production best practices（LearnKube、<https://learnkube.com/production-best-practices>） | 資源、確かめ、イメージの版 |
| NSA と CISA の Kubernetes Hardening Guide 1.2 版 | 読み取り専用の root（要約だけ読んだ） |
