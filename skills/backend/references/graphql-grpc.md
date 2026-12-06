# GraphQL と gRPC の決まり

> **3 行でわかる要約**
> 1. gRPC の .proto と GraphQL のスキーマとサーバーの設定を、10 の決まりで書くための参考資料です。
> 2. 検査の graphql-grpc-check は、.proto を基点のブランチの版と比べます。GraphQL では、サーバーの上限の欠けを落とします。
> 3. 既定は差分の足した行だけを見ます。buf（.proto の検査の道具）は、入っていれば回します。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| gRPC | Google が作った、関数を呼ぶ形の API の仕組み。形は .proto のファイルに書く |
| Protocol Buffers | .proto に書く、データの形の言語。フィールドごとに番号を持ち、送る中身は名前ではなく番号で並ぶ |
| フィールドの番号 | .proto のフィールドの `= 3` の数。送る中身の鍵になるので、一度出したら変えられない |
| reserved | 消したフィールドの番号と名前を、二度と使わないと宣言する行 |
| package の版 | `shop.orders.v1` の末尾の `v1`。壊す変更は `v2` の package を別に作る |
| GraphQL | 呼び手が欲しい欄を問い合わせの文で選ぶ API の仕組み。形はスキーマ（.graphql）に書く |
| introspection | GraphQL のスキーマの全部を、問い合わせで読み出す仕組み |
| 深さ | 問い合わせの入れ子の段の数。友だちの友だちの友だち、のように段が増えると、読む行が掛け算で増える |
| 重さ | 問い合わせ 1 回でサーバーがする仕事の見積もり。費用（cost）、字句の数、別名の数で数える |
| batching | 1 回の HTTP の要求に、問い合わせを並べて送る仕組み。並べた数だけ仕事が増える |
| 別名（alias） | 同じフィールドを名前を変えて何度も呼ぶ書き方。深さは浅いまま仕事を増やせる |

## 2. 10 の決まり

決まりは 10 個で、調査報告書の 11-6 節の I が元です。「検査」の列は、graphql-grpc-check の決まりの名前です。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | .proto の先頭に `syntax = "proto3";` か `edition = "2023";` を書く | Protocol Buffers の proto3 の手引き | [syntax] |
| 2 | package の末尾に版を付ける（`shop.orders.v1`） | Google AIP-185、buf の PACKAGE_VERSION_SUFFIX | [版]（WARN） |
| 3 | フィールドか enum の値を消したら、番号と名前の両方を reserved に入れる。入れた reserved は外さない | Proto Best Practices、proto3 の手引きの「Deleting Fields」 | [reserved] |
| 4 | 今あるフィールドの番号を変えない。番号を別の名前に使い回さない | Proto Best Practices「Don't Re-use a Tag Number」 | [番号の変更] |
| 5 | 今あるフィールドの型と形（repeated、map、oneof の出入り）を変えない | Proto Best Practices、Google AIP-180 | [型の変更] |
| 6 | 一覧を返すフィールドに、件数の上限の引数（first か limit）を置く | GraphQL Foundation の Security、OWASP の GraphQL Cheat Sheet | [一覧の上限]（WARN） |
| 7 | 本番では introspection を閉じる | OWASP の GraphQL Cheat Sheet、GraphQL Foundation の Security | [introspection] |
| 8 | 問い合わせの深さに上限を掛け、超えた問い合わせは動かす前に断る | 同じ 2 つ | [深さの上限] |
| 9 | 問い合わせの重さ（費用・字句の数・別名の数のどれか）に上限を掛ける | 同じ 2 つ | [重さの上限] |
| 10 | まとめての問い合わせは受けないか、1 回の要求の件数に上限を掛ける | 同じ 2 つ | [batching] |

調査報告書の案の 3 つは、決まり 4・7・8 に当たります。案の「件数の上限」は、スキーマの引数（決まり 6）とサーバーの重さ（決まり 9）の 2 つに分けました。スキーマだけでは別名で件数を増やせるからです。決まり 1・2・3・5・10 は、出どころの文書を読んで足しました。

決まり 2 と 6 を WARN にしたのは、正しい例外があるからです。古い package の名前は、変えると呼び手が全部壊れます。一覧の中には、件数が契約で決まって増えない物もあります。

## 3. 契約の検査（contract-check）との分担

この検査は、`../scripts/contract-check.sh`（OpenAPI の契約の検査）と同じ考えで作りました。壊す変更を版で分け、一覧は件数を絞ります。見るファイルは重なりません。

| 考え | OpenAPI（contract-check） | gRPC と GraphQL（graphql-grpc-check） |
|---|---|---|
| 版の決め方 | パスの頭の `/v1/` か api-version（[版]） | package の末尾の `v1`（[版]） |
| 消す変更 | 操作の削除、応答の欄の削除 | 消したフィールドの番号と名前を reserved に入れる（[reserved]） |
| 型の変更 | 応答の欄の型の変更 | フィールドの型と形の変更（[型の変更]）。番号の変更も落とす |
| 一覧の上限 | limit の maximum（[起点の送り]） | first か limit の引数（[一覧の上限]）。最大はサーバーで掛ける |
| 比べ方 | 旧版と新版の 2 つの JSON を渡す | 基点のブランチの版を `git show` で読む。`--compare` で 2 つのファイルも比べられる |

エラーの形・認可・冪等キーの決まりは、`contract-and-errors.md` と `authz-and-exfil.md` のものを gRPC と GraphQL にも使います。GraphQL の認可は、つながりの先（edges と node）の資源にも 1 件ずつ掛けます。出どころは OWASP の Access Control です。

## 4. .proto の比べ方

比べる版は、`--base` のブランチ（既定は main）と HEAD の分岐点の版です。`git show <分岐点>:<パス>` で読み、作業ツリーの今の版と比べます。分岐点に無いファイルは、新しいファイルとして比べません。

| 前の版 | 今の版 | 判定 |
|---|---|---|
| フィールド a（番号 3） | 同じ名前で番号 9 | [番号の変更] |
| フィールド a（番号 3） | 番号 3 を名前 b が使う | [番号の変更]。名前を変えると JSON の欄が壊れる |
| フィールド a（int64） | 同じ名前で int32 | [型の変更] |
| repeated、map、oneof の中 | 単数、別の型、oneof の外 | [型の変更]。生成されたコードの形が変わる |
| フィールド a（番号 3） | 消えた。reserved が番号か名前の片方だけ | [reserved] |
| reserved 3 | reserved から 3 が消えた | [reserved]。3 を新しく使えば [番号の変更] も出る |
| フィールド a（番号 3） | 消えた。`reserved 3;` と `reserved "a";` がある | 通る |
| 無い | 新しいフィールド（番号 7） | 通る |

proto3 の `optional` の付け外しは、型の変更に数えません。送る中身は変わらず、変わるのは生成されたコードの関数（値が在るかを調べる物）だけだからです。この差は buf breaking が見ます。message や enum を丸ごと消した変更と、rpc の削除も、buf breaking に任せます。editions の書き方の reserved（名前を引用符で囲まない形）も読みます。

## 5. GraphQL のスキーマの読み方

見るのは .graphql と .gql のファイルで、type と interface のフィールドだけです。input と enum の中身と、説明の文字列とコメントは読み飛ばします。

一覧を返すフィールドとは、型が `[Order!]!` のように角括弧で囲まれた物です。名前が Connection で終わる型（起点の送りの型）を返すフィールドも、一覧と見なします。どちらも、引数に上限の名前が 1 つも無ければ WARN です。上限の名前は first・last・limit・take・pageSize・perPage・top の 7 つです。

次の 2 つは問いません。1 つ目は、中身が組み込みの型か、対象のファイルで宣言した scalar と enum の一覧です。組み込みの型は String・Int・Float・Boolean・ID です。2 つ目は、Connection で終わる型の edges と nodes で、親のフィールドの first で件数が決まります。引数の最大値は、スキーマに書く場所が無いので、サーバーの実装で掛けます。

この検査は、コードの中に書いたスキーマ（gql や typeDefs の文字列）を見ません。スキーマを .graphql のファイルに分けておくと、この検査とレビューの両方で読めます。

## 6. サーバーの設定の見つけ方

サーバーは、次の呼び出しで見つけます。呼び出しの括弧の中に足した行があれば、そのファイルの設定を全部見ます。設定を別の変数に分けて書いても拾うためです。括弧の外だけを変えたときは、足した行にある書き方（`introspection: true` など）だけを見ます。

| サーバー | 見つける呼び出し | 言語 |
|---|---|---|
| Apollo Server | `new ApolloServer(` | JavaScript・TypeScript |
| GraphQL Yoga | `createYoga(` | JavaScript・TypeScript |
| Strawberry | strawberry を読み込むファイルの `strawberry.Schema(` と `Schema(` | Python |

決まりごとに、満たしたと見なす書き方は次の表のとおりです。コメントと文字列の中の語は見ません。

| 決まり | Apollo Server | GraphQL Yoga | Strawberry |
|---|---|---|---|
| [introspection] | `introspection:` に true 以外の式。書かなければ WARN（既定は NODE_ENV だけで決まる） | `useDisableIntrospection(` か `NoSchemaIntrospectionCustomRule` | `DisableIntrospection` か `NoSchemaIntrospectionCustomRule` |
| [深さの上限] | `depthLimit(`（graphql-depth-limit）、`maxDepthRule(`、GraphQL Armor | `maxDepthPlugin(`、`useDepthLimit(`、GraphQL Armor | `QueryDepthLimiter` |
| [重さの上限] | `costLimitRule(`、`createComplexityLimitRule(`、`maxTokensRule(`、`maxAliasesRule(`、GraphQL Armor | `costLimitPlugin(`、`maxTokensPlugin(`、`maxAliasesPlugin(`、GraphQL Armor | `MaxTokensLimiter` か `MaxAliasesLimiter` |
| [batching] | `allowBatchedHttpRequests: true` は FAIL。件数の上限の設定が無いため | `batching: true` と、limit の無い `batching: {…}` は WARN（既定の上限は 10） | `batching_config` に `max_operations` が無ければ FAIL |

GraphQL Armor は、Apollo Server と Yoga に深さ・費用・別名・字句の数の上限をまとめて足す部品です。部品の既定では全部の上限が有効なので、Armor の 3 つの名前のどれかがあれば満たしたと見なします。3 つは `ApolloArmor`・`EnvelopArmor`・`EnvelopArmorPlugin` です。ただ、`maxDepth: { enabled: false }` のように切った部品は、無いと見なします。

`introspection: true` は、本番かどうかを問わず FAIL にします。開発だけで開くなら、`introspection: process.env.NODE_ENV !== 'production'` のように式で書きます。GraphQL Foundation の文書は、閉じるだけでは足りないので、名前の候補（did you mean）も消して認可を重ねるよう書いています。自社の画面だけが呼ぶなら、許した問い合わせだけを通す仕組み（trusted documents）も足します。Apollo Server の `hideSchemaDetailsFromClientErrors` は、名前の候補を消す設定です。

上限の値は、検査では問いません。値は、計画の問い合わせの表と p99 の予算から決めます。雛形に入れた深さ 8・費用 3000・別名 15・まとめての件数 5 は、どれも置いた値です。

## 7. 許す注釈の形

許す注釈は `graphql-grpc-check-ok: [<決まり>] <理由>` の形です。同じ行の末尾か、すぐ上のコメントだけの行に書きます。決まりの名前の無い注釈と、理由の無い注釈は効きません。1 つの注釈で黙らせる決まりを、名前で絞るためです。

```ts
// graphql-grpc-check-ok: [introspection] 公開の API で、利用者が型を読んで問い合わせを組むため
introspection: true,
```

許せる決まりは 5 つで、[一覧の上限] と、サーバーの設定の 4 つの決まりです。上限を前段の仕組み（API のゲートウェイなど）で掛けるときに使い、理由に掛ける場所を書きます。.proto の決まり（[syntax]・[reserved]・[番号の変更]・[型の変更]）には、許す注釈がありません。送る中身が壊れる変更だからで、要るなら新しい版の package を作ります。

## 8. 範囲と道具

範囲は 3 つです。古いコードで鳴らないよう、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る物 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | 分岐点からの足した行。commit 前の変更と、git に入っていない新しいファイルの全行も含む。.proto は、変わったファイルを前の版と比べる |
| 全体 | `--all` | ディレクトリの全部の行。git があれば、.proto を分岐点の版と比べる |
| 2 つの比較 | `--compare <旧.proto> <新.proto>` | 2 つのファイルを比べる。git の無い場所や、試験の材料に使う |

見ないファイルは、どの範囲でも同じです。道筋に `fixtures` を含むファイルと、`node_modules`・`.venv`・`build`・`dist` の下です。

道具は buf の 1 つで、PATH から探して回します。対象のツリーの `node_modules/.bin` の物は動かしません。他人の PR を検査するとき、PR の中の実行ファイルが動いてしまうからです。2026-12-06 の時点で、この Mac には buf が入っていません。無いときは INFO の 1 行を出し、この検査の照合だけで判定します。入れる時期は、依頼者の承認のあとです。

| 道具 | 回す条件 | 回し方 |
|---|---|---|
| buf lint | 対象に .proto がある | buf.yaml のある上のディレクトリか、対象のディレクトリで `buf lint` |
| buf breaking | 対象に .proto があり、分岐点がある | `buf breaking --against '<リポジトリ>/.git#ref=<分岐点>,subdir=<置き場>'` |

buf lint の指摘は、差分の範囲では足した行に当たる物だけを FAIL にします。外の指摘は件数を INFO に出します。buf breaking の指摘は、変更そのものを見るので全部を FAIL にします。止めるときは `GRAPHQL_GRPC_CHECK_NO_TOOLS=1` を付けます。

## 9. 機械で見ない決まり

次の 4 つは検査で見ず、設計とレビューで確かめます。

| 決まり | 確かめ方 | 出どころ |
|---|---|---|
| 認可を資源 1 件ごとに、edges と node まで掛ける | 計画の認可の表に、GraphQL の型ごとの行を置く | OWASP の Access Control |
| 本番でエラーの詳しい中身（スタックトレース、名前の候補）を返さない | Apollo Server は `includeStacktraceInErrorResponses` と `hideSchemaDetailsFromClientErrors`、Yoga は `maskedErrors` を雛形どおりにする | OWASP、GraphQL Foundation |
| 自社の画面だけが呼ぶ API は、許した問い合わせだけを通す | trusted documents（persisted operations）の置き場を計画に書く | GraphQL Foundation |
| 新しい enum の値の先頭は 0 の UNSPECIFIED にし、2 つの状態でも将来増えるなら真偽値でなく enum にする | レビューで .proto を読む | Proto Best Practices |

## 10. 確かめた物と、確かめていない物

2026-12-06 に、出典の文書で次の事実を確かめました。Apollo Server の introspection は既定で開いていて、NODE_ENV が production のときだけ閉じます。allowBatchedHttpRequests の既定は false です。Yoga の batching は既定で切れていて、入れたときの上限は 10 件です。Strawberry でも batching は既定で切れていて、入れるときの上限は `max_operations` で書きます。buf の git の入力は `.git#ref=<commit>,subdir=<置き場>` の形です。

次の物は、文書で確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| `depthLimit(`（graphql-depth-limit）と `createComplexityLimitRule(` と `createComplexityRule(` と `costAnalysis(` の関数の名前 | npm と GitHub の説明のページを道具で読めなかった。OWASP は部品の名前だけを挙げる | 部品を入れて、型の定義を読む |
| `useDepthLimit(`（@envelop/depth-limit）の名前 | 文書を開いていない | 同上 |
| `ApolloArmor` と `EnvelopArmorPlugin` に設定を渡す書き方と、maxAliases の鍵の名前 | 文書の設定の例は GraphQLArmorConfig の形だけだった | 部品を入れて、雛形を tsc で読む |
| `useDisableIntrospection` の isDisabled に関数を渡す書き方 | 文書は「要求や文脈で切り替えられる」と書くだけだった | 同上 |
| `from strawberry.schema.config import StrawberryConfig` の置き場 | 文書の例は StrawberryConfig の使い方だけだった | Strawberry を入れて、雛形を読み込む |
| Yoga の introspection の既定 | 文書は既定を書かず、閉じる部品だけを示す | Yoga を動かして問い合わせる |
| buf の出力の読み方（`path:line:col:message`） | 文書の例の 1 行から決めた。本物の buf は回していない | buf を入れて、雛形と負例で回す |
| git の worktree で `.git` がファイルのときの buf breaking | 試していない | worktree の中で buf breaking を回す |

自己試験では、決まった中身を出すスクリプトを本物の buf の代わりに置き、出力の読み方を確かめます。雛形と完成例のコードは、GraphQL の部品を入れて動かしていません。

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

- OWASP「GraphQL Cheat Sheet」。<https://cheatsheetseries.owasp.org/cheatsheets/GraphQL_Cheat_Sheet.html>
- GraphQL Foundation「Security」。<https://graphql.org/learn/security/>
- Protocol Buffers「Proto Best Practices」。<https://protobuf.dev/best-practices/dos-donts/>
- Protocol Buffers「Language Guide (proto 3)」。<https://protobuf.dev/programming-guides/proto3/>
- Google AIP-180「Backwards compatibility」。<https://google.aip.dev/180>
- Google AIP-185「API Versioning」。<https://google.aip.dev/185>
- buf の文書「Lint rules」と「Breaking change rules」と「Inputs」。<https://buf.build/docs/lint/rules/>、<https://buf.build/docs/breaking/rules/>、<https://buf.build/docs/reference/inputs/>
- Apollo Server の文書「API Reference: ApolloServer」。<https://www.apollographql.com/docs/apollo-server/api/apollo-server>
- GraphQL Yoga の文書「Request Batching」と「Introspection」。<https://the-guild.dev/graphql/yoga-server/docs/features/request-batching>
- Strawberry の文書「Query Batching」と「Extensions」。<https://strawberry.rocks/docs/guides/query-batching>
- GraphQL Armor の文書「Max Depth」と「Cost Limit」。<https://escape.tech/graphql-armor/docs/plugins/max-depth>
