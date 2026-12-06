# CI と依存の更新の決まり

> **3 行でわかる要約**
> 1. GitHub Actions のワークフローと依存の更新で守る 10 の決まりを、出どころつきで並べた資料です。
> 2. 検査の ci-check は 8 つの決まりを行と字下げで読んで落とし、残る 2 つは人が確かめます。
> 3. CI の設定を書くとき、依存を足すとき、ci-check の FAIL を直すときに開いてください。

## 用語

資料に出る言葉を先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| ワークフロー | GitHub Actions の手順を書いた YAML。リポジトリの根の .github/workflows に置く |
| 部品（action） | ワークフローが uses で呼ぶ、他人か自分の手順のまとまり |
| commit SHA | commit の中身から計算した 40 桁の値。版の札と違い、後から付け替えられない |
| GITHUB_TOKEN | 実行ごとに GitHub が渡す札。permissions で許す範囲を決める |
| OIDC | 実行ごとに一時の資格を借りる仕組み（OpenID Connect）。長く使う鍵を置かずに済む |
| 外から来る値 | PR の題名や本文、ブランチの名前など、リポジトリの外の人が書ける値 |
| ロックファイル | 依存の版を 1 つに固定した記録。npm では package-lock.json |
| Dependabot | GitHub の、依存の版を上げる PR を自動で出す仕組み。Renovate も同じ役の道具 |

## 1. 10 の決まり

決まりは 10 個で、調査報告書の 11-6 節の G を表にしました。「検査」の列は、どこで落とすかを示します。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | 部品の uses は 40 桁の commit SHA で固定する。版は同じ行のコメントに書く | 出典 1 の Using third-party actions、出典 3 | ci-check の [固定] |
| 2 | ワークフローの頭に permissions を書き、既定を contents: read にする。write-all を書かず、書き込みは要る job に下ろす | 出典 1 の GITHUB_TOKEN の節、出典 2 | ci-check の [権限]（頭の書き込みは WARN） |
| 3 | run と script に、外から来る値を直に埋めない。env に移し、シェルの変数で読む | 出典 1 と出典 4 の script injection の節 | ci-check の [注入]（inputs と outputs は WARN） |
| 4 | pull_request_target と workflow_run の中で、PR の head を取り出さない | 出典 1 の untrusted code checkout の節 | ci-check の [pr-target] |
| 5 | 長く使うクラウドの鍵を秘密に置かない。OIDC で一時の資格を借りる | 出典 1 の OpenID Connect の節 | ci-check の [鍵]（WARN） |
| 6 | CI の中は npm ci で入れる。npm install はロックファイルを書き換える | 調査報告書の 11-3 節の表 | ci-check の [npm-ci] |
| 7 | 依存の自動更新の設定（Dependabot か Renovate）を置き、github-actions と使う生態系の項目を入れる | 出典 1 の Dependabot の節 | ci-check の [更新]（WARN）と [設定] |
| 8 | 依存を書いた一覧（package.json など）の隣に、ロックファイルを置いて commit する | 出典 5 の A03 | ci-check の [ロック] |
| 9 | ワークフローの置き場を CODEOWNERS に入れ、変更に決まった人の承認を求める | 出典 1 の CODEOWNERS の節 | 人の確認 |
| 10 | 公開リポジトリでは、自前の機械（self-hosted runner）を使わない | 出典 1 の self-hosted runners の節 | 人の確認 |

決まり 9 と 10 を機械で見ない理由は、リポジトリの設定に答えがあるからです。CODEOWNERS が効くかはブランチの保護の設定で決まり、公開か非公開かはファイルからは分かりません。

調査報告書の G には、開発用の部品に見つかった穴をどう扱うかもありました。これは決まりではなく判断なので、表に入れていません。穴は trivy（依存の既知の穴を探す道具）が数え、足した部品の差分は deps-diff が知らせます。

### 1-1. infra のほかの検査との分け方

ci-check は、どのプロジェクトの CI にも掛ける広い網です。同じ物を見る検査が infra に 2 つあるので、受け持ちを次の表で分けます。

| 見る物 | ci-check | ほかの検査 |
|---|---|---|
| uses の固定 | 40 桁の SHA の形かを見る（決まり 1） | deps-diff の --uses は、資格を借りるワークフローの全部の行を許す形の一覧で見る。より固い |
| 依存の自動更新 | github-actions と npm ほかの項目を見る | container-check の CTR-003 が docker の項目を見る |
| Python のロックファイル | 見ない | py-check の [設定] が pyproject.toml の隣を見る（WARN） |
| 部品の版の変化 | 見ない | deps-diff がロックファイルの差分を出す |

資格を借りるワークフロー（クラウドへ配る CI）には、deps-diff の --uses も回してください。手順は `../SKILL.md` の手順 13 にあります。

## 2. 落とす書き方と、落とさない書き方

決まりの名前ごとに、落とす例と落とさない例を並べます。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [固定] | 版の札（@v4、@main）、短い SHA、折り返しの値、流れの書き方（{uses: …}）の札、外の再利用のワークフローの札 | 40 桁の SHA と同じ行の版のコメント、./ で始まる手元の部品、docker:// の sha256 の固定 |
| [権限] | 頭の permissions の欠け、頭か job の write-all | 頭の contents: read、job の中の書き込みの権限 |
| [注入] | run と script の中の github.event の多くの値と github.head_ref。シェルのコメントに書いた式も落とす | env の値の中の式、if の条件の中の式、番号と SHA の値 |
| [pr-target] | pull_request_target か workflow_run のワークフローで、ref に PR の head を渡す書き方、gh pr checkout、PR の head を取る git fetch | pull_request のワークフローの head の取り出し、PR の番号だけを使う手順 |
| [鍵] | secrets の名前に ACCESS_KEY・SECRET_KEY・SA_KEY・CREDENTIALS・CLIENT_SECRET を含む物、aws-access-key-id の入力 | OIDC の役割の名前（role-to-assume など） |
| [npm-ci] | run の中の npm install、npm i、npm add | npm ci、名前の欄とシェルのコメントの中の語 |
| [更新] | 自動更新の設定が無い、dependabot.yml に要る生態系の項目が無い | Renovate の設定がある（生態系は見ない） |
| [設定] | dependabot.yml の version: 2 の欠け、項目の package-ecosystem・directory・interval の欠け、読めない Renovate の JSON | 4 つが揃った項目 |
| [ロック] | 依存があるのにロックファイルが無い、読めない JSON のロックファイル。2 つの道具のロックファイルは WARN | 依存の無い package.json、ワークスペースの根のロックファイル |
| [YAML] | 字下げのタブ | 空白の字下げ |

シェルのコメントに書いた式を落とす理由は、GitHub がシェルより先に式を展開するからです。コメントに書いた題名でも、改行を含めばシェルの命令として動きます。

## 3. 外から来る値の見分け方

[注入] は、外から来る値かどうかを式の中の名前で見分けます。出典 4 は、外から来る値の名前の末尾を 10 個挙げています。

| 出典 4 の末尾の名前 |
|---|
| body、default_branch、email、head_ref、label |
| message、name、page_name、ref、title |

ci-check は、この一覧より広く取ります。github.event の下の値は、末尾が下の表の安全な名前でなければ、全部を外から来る値として落とします。

| 扱い | 名前 | 理由 |
|---|---|---|
| 落とす（FAIL） | github.event の下の値の多く、github.event そのもの、github.head_ref | 外の人が書ける文字を含みうる |
| 通す | 末尾が number・id・sha・before・after・head_sha の値 | 数か 16 進の値で、命令の文字を含まない |
| 知らせる（WARN） | inputs の値、steps と needs の outputs | 呼ぶ側か前の手順が、外から来た値を渡すことがある |

直し方は、式を env の値に移し、run の中ではシェルの変数として引用符つきで読む形です。完成例の最後の手順が、その書き方の見本です。

## 4. ワークフローの中身で読む決まり

[権限] と [pr-target] は、差分の行ではなくファイルの中身で読みます。どちらも、離れた 2 か所の組み合わせで危なさが決まるからです。

例として、古いワークフローの on へ pull_request_target を足すとします。足した行は 1 行でも、前からあった head の取り出しが危なくなります。そこで、差分に入ったワークフローは全部の行を読み、[pr-target] は取り出しの行の番号で落とします。

on の読み方は、頭の段の on の行と、その下の字下げの深い行です。pull_request_target か workflow_run の語があれば、危ない引き金として扱います。

## 5. 依存の自動更新とロックファイル

[更新] は、ワークフローと依存の一覧ごとに、自動更新の設定を上の階層へ探します。探す名前は次の表の 8 つで、最初に見つけた 1 つを使います。

| 道具 | 置き場（リポジトリの根から） |
|---|---|
| Dependabot | .github/dependabot.yml、.github/dependabot.yaml |
| Renovate | renovate.json、renovate.json5、.renovaterc、.renovaterc.json、.github/renovate.json、.github/renovate.json5 |

Dependabot なら、項目の package-ecosystem に要る名前があるかも見ます。ワークフローと action.yml には github-actions、依存の一覧には次の表の名前が要ります。directory の一致までは見ていません。

| 依存の一覧 | ロックファイル | package-ecosystem |
|---|---|---|
| package.json | package-lock.json、npm-shrinkwrap.json、yarn.lock、pnpm-lock.yaml、bun.lock、bun.lockb | npm |
| go.mod | go.sum | gomod |
| Cargo.toml | Cargo.lock | cargo |
| Gemfile | Gemfile.lock | bundler |
| composer.json | composer.lock | composer |

[ロック] は、依存の一覧に依存が 1 つでもあれば、同じ場所のロックファイルを探します。無ければ上の階層を見ますが、使うのはワークスペースの根の物だけです。根と見なす場所は 2 種類です。package.json に workspaces があるか pnpm-workspace.yaml がある場所と、Cargo.toml に [workspace] がある場所です。

Python のロックファイルは、python のスキルの py-check が見ます。Dockerfile の元のイメージの更新は、container-check の CTR-003 が見ます。

## 6. 許す注釈の形

許す注釈は `ci-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。理由の無い注釈は効きません。

| 許せる | 許せない |
|---|---|
| [鍵]、[npm-ci]、頭の書き込みの権限（WARN）、[注入] の inputs と outputs（WARN） | [固定]、[注入] の github.event、[pr-target]、write-all と permissions の欠け、[更新]、[ロック]、[設定] |

[注入] と [pr-target] に注釈を作らない理由は、外の人のコードと文字が動く書き方だからです。直し方が決まっているので、書き方を直します。次の例は、道具を版で固定して入れる手順の書き方です。

```yaml
      - run: npm install -g example-tool@1.2.3  # ci-check-ok: 道具を版で固定して入れるため
```

## 7. 範囲と道具

範囲は 2 つで、既定は差分の行だけです。古い CI で検査が何十件も鳴るのを避けるためです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | --base（既定は main） | 分岐点からの足した行。commit 前の変更と、git に入っていない新しいファイルの全行も含む。ワークフローの頭の決まりは中身で読む |
| 全体 | --all | ディレクトリの全部の行。git の外でも動く |
| 試験の材料 | --fixture | 一時の場所に写し、名前の末尾の .in を外してから全体を見る |

どの範囲でも、道筋に fixtures・node_modules・.venv・build・dist を含めば見ません。

道具は 2 つで、PATH にあるときだけ回します。対象のツリーの中の node_modules と .venv の実行ファイルは動かしません。他人の PR を検査するとき、PR の中の物が動いてしまうからです。CI_CHECK_NO_TOOLS=1 で、道具を回さずに止められます。

| 道具 | 見る物 | 回し方 |
|---|---|---|
| actionlint | ワークフローの書き方の誤りと、run の中のシェルの誤り | actionlint -oneline <ファイル…> |
| zizmor | Actions の危ない書き方（注入、権限、資格の残り） | zizmor --offline --format github <ファイル…> |

差分の範囲で FAIL になるのは、足した行に当たる指摘だけです。差分の外の指摘は、件数を INFO の 1 行で出します。道具が無ければ、その旨を INFO の 1 行で出し、行の照合だけで判定します。

## 8. 雛形と完成例

雛形は 2 つで、写す先はリポジトリの根の .github の下です。完成例は、雛形を写したリポジトリの形をそのまま置いています。

| 物 | 置き場 | 中身 |
|---|---|---|
| ワークフローの雛形 | `../templates/ci/workflow.yml` | 頭の contents: read、SHA で固定した 2 つの部品、npm ci、env を通した PR の題名 |
| 自動更新の雛形 | `../templates/ci/dependabot.yml` | github-actions と npm の項目。週に 1 回 |
| 完成例 | `../examples/ci/package.json` と同じ場所の .github の下 | 雛形の写しと、依存の無い package.json とロックファイル |
| 負例 | `../evals/fixtures/ci/bad/web/package.json.in` と同じ場所の .github の下 | 8 つの FAIL と 2 つの WARN |

雛形と完成例の一致は、ci-check の自己試験が確かめます。完成例のワークフローは、My-Lab の根の .github には置いていません。My-Lab に CI を足す承認は無いからです。

雛形の uses の SHA は、2026-12-06 に git ls-remote で引いた値です。指す先は、actions/checkout の v7.0.1 と actions/setup-node の v7.2.0 の commit です。写したあとの更新は、Dependabot の PR に任せます。

## 9. 確かめた物と、確かめていない物

出典 1 と出典 4 は、2026-12-06 に読みました。決まり 1〜5 と 7・9・10 の中身と、外から来る値の名前の末尾の 10 個を確かめています。次の物は確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 出典 2 の本文 | ページが画面の側で組み立てる作りで、道具で中身を読めなかった | ブラウザで開いて、決まり 1〜5 と食い違わないかを読む |
| actionlint の -oneline の出力の形 | 道具が手元に無い。自己試験は決まった出力を返す代わりのスクリプトで確かめる | actionlint を入れて、負例で回す |
| zizmor の --offline と --format github と、その出力の形 | 同じ | zizmor を入れて、負例で回す |
| setup-node の v7 の入力の名前（node-version と cache） | 部品の文書を読んでいない | 部品の README を読むか、雛形を写したリポジトリで回す |
| 出典 1 にある、SHA の固定に代わるワークフローのロックファイルの仕組み | 出典 1 に一言あるだけで、書き方を読んでいない | 仕組みの文書を読み、決まり 1 に足すかを決める |

雛形の SHA は git ls-remote の結果で、部品の中身は読んでいません。SHA は、写す前に部品の持ち主のリポジトリの物かを確かめてください。出典 1 は、フォークの SHA を使わないよう求めています。

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

1. GitHub Docs「Security hardening for GitHub Actions」。https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
2. GitHub Well-Architected「Securing GitHub Actions Workflows」。https://wellarchitected.github.com/library/application-security/recommendations/actions-security/ （開くと learn.github.com へ移る）
3. GitHub Changelog の 2025-08-15 の記事（SHA の固定を方針で強制できる）。https://github.blog/changelog/2025-08-15-github-actions-policy-now-supports-blocking-and-sha-pinning-actions/
4. GitHub Docs「Script injections」。https://docs.github.com/en/actions/concepts/security/script-injections
5. OWASP Top 10 の 2025 年版の A03（ソフトウェアのサプライチェーンの失敗）。調査報告書の出典 4
