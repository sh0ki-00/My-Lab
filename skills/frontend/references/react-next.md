# React と Next.js の決まり

> **3 行でわかる要約**
> 1. React と Next.js の App Router で、サーバーで動くコードを守る 10 の決まりです。
> 2. 検査の react-next-check は、既定で git diff の足した行だけを見て、8 つの決まりを機械で落とします。
> 3. next と react-server-dom-* の版は、公開の勧告の直った版と比べます。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| App Router | Next.js の app/ の下に画面を置く作り。部品は既定でサーバーで動く |
| Server Action | `"use server"` を書いた関数。ブラウザのフォームから POST の要求で呼ばれる |
| `"use client"` | ファイルの頭に書き、そのファイルの部品をブラウザでも動かす印 |
| server-only | 読み込むと、ブラウザの部品から読んだときにビルドが止まる部品 |
| データの層（DAL） | データベースと秘密を読むのを 1 か所に集めた、サーバーだけの層。Data Access Layer の略 |
| DTO | 画面に要る欄だけを写した値。データの行をそのまま渡さないために作る |
| Route Handler | app/ の下の route.ts に書く、HTTP の口の関数 |
| 消毒 | HTML から、スクリプトになる部分を取り除くこと。DOMPurify（消毒の部品）の sanitize で行う |
| 勧告 | 作り手が出す、穴の中身と直った版の知らせ |

## 2. 10 の決まり

決まりは 10 個で、調査報告書の 12-3 節の候補 K が元です。「検査」の列はどこで落とすかを示し、人の確認の決まりはレビューで見ます。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | next と react-server-dom-* は、勧告の直った版より古い版を使わない | React と Next.js の勧告（4 節） | react-next-check の [版] |
| 2 | Server Action は、データに触る前に、呼んだ人と持ち主を確かめる | Next.js「Data Security」「Server Actions」 | react-next-check の [認可] |
| 3 | Server Action の引数は、データに触る前にスキーマの parse か safeParse で検証する | Next.js「Server Actions」 | react-next-check の [検証] |
| 4 | Server Action が返す値は、画面に要る欄だけにする | Next.js「Data Security」 | react-next-check の [返り値]（WARN） |
| 5 | データベースと秘密を読むファイルは、先頭で server-only を読み込む | Next.js「Data Security」 | react-next-check の [server-only]（WARN） |
| 6 | `"use client"` のファイルでは、NEXT_PUBLIC_ の付かない環境変数を読まない | Next.js「Environment Variables」 | react-next-check の [環境変数] |
| 7 | `"use client"` のファイルでは、データベースの部品や Node.js の標準の部品を読み込まない | Next.js「Data Security」 | react-next-check の [サーバー専用] |
| 8 | dangerouslySetInnerHTML の値は、同じ式で消毒する | Next.js「JSON-LD」、`cross-cutting.md` の安全の節 | react-next-check の [innerHTML] |
| 9 | Route Handler の書き込みの口（POST・PUT・PATCH・DELETE）も、呼んだ人を確かめる | Next.js「Data Security」の監査の節 | react-next-check の [認可]（WARN） |
| 10 | ブラウザの部品の props は、要る欄だけの型にする。データの行を丸ごと渡さない | Next.js「Data Security」 | 人の確認 |

決まり 2 の「持ち主」は、行の持ち主が呼んだ人と同じかの確かめです。Next.js の文書は、スキーマの検証が形しか見ないことを強く書いています。形が正しい ID でも、他人の行を指せるからです。持ち主の条件は検査で見分けられないので、レビューの人が読みます。

決まり 9 は、外の決済の通知のように公開の口があるので WARN に留めます。公開の口には、理由の注釈を付けます。

ほかのスキルとの分け方は次の表のとおりです。型の決まりは typescript のスキルが持つので、ここでは繰り返しません。

| 物 | 持ち主 |
|---|---|
| 型の決まりと tsconfig | `skills/typescript/references/ts-rules.md` |
| 部品の動く場所、状態の置き場、エラーの 2 文 | `architecture-and-state.md` |
| CSP（読み込みと実行を絞る HTTP ヘッダー）と、鍵の名前の決まり | `cross-cutting.md` の安全の節 |
| 決まり 8 の機械の照合 | このスキルの react-next-check |

## 3. Server Action の書き方

Server Action は、画面に出していなくても、POST の要求を送れる人なら誰でも呼べます。ページで認証していても、その確かめはアクションには及びません。そこで本体を、認可・検証・データ・返り値の順に書きます。

| 順 | すること | 書き方の例 |
|---|---|---|
| 1 | 呼んだ人を session から決める | `const user = await requireUser()` |
| 2 | 外から来た値をスキーマで確かめる | `const parsed = Input.safeParse(...)` |
| 3 | 持ち主の条件でデータを読み書きする | `db.post.deleteOwned(id, user.id)` |
| 4 | 画面に要る値だけを返す | `return { ok: true }` |

雛形は `../templates/react-next/server-action.ts` にあります。完成例は `../examples/react-next/app/posts/actions.ts` で、説明は `../examples/react-next/react-next-example.md` にあります。

Next.js の文書は、認可と検証をデータの層に任せる書き方も勧めています。その場合、アクションの本体には確かめが現れないので、検査は [認可] で落とします。任せた先の関数を、許す注釈に書いて通します（6 節）。

## 4. 版の表

直った版は、勧告の本文で確かめた値です。正式の版は「系列」の範囲の版に、先行の版（canary）は「先行の版」の範囲の版に掛けます。系列の版が直った版より古ければ、FAIL にします。

勧告 1 は Next.js の CVE-2025-66478 です。遠隔からコードを動かせる穴で、深刻度は最高の 10.0 です。

| 系列 | 直った版 |
|---|---|
| 15.0.x | `15.0.5` |
| 15.1.x | `15.1.9` |
| 15.2.x | `15.2.6` |
| 15.3.x | `15.3.6` |
| 15.4.x | `15.4.8` |
| 15.5.x | `15.5.7` |
| 16.0.x | `16.0.7` |
| 15 の先行の版 | `15.6.0-canary.58` |
| 16 の先行の版 | `16.1.0-canary.12` |
| 14.3.0-canary.77 以降の先行の版 | 14 の安定版へ下げる（`14.2.35`） |

勧告 2 は、2025-12-11 の Next.js の勧告です。サービスを止める穴とコードが見える穴の、3 つを直します。番号は CVE-2025-55184、CVE-2025-67779、CVE-2025-55183 です。

| 系列 | 直った版 |
|---|---|
| 13.3 から 14.x | `14.2.35` |
| 15.0.x | `15.0.7` |
| 15.1.x | `15.1.11` |
| 15.2.x | `15.2.8` |
| 15.3.x | `15.3.8` |
| 15.4.x | `15.4.10` |
| 15.5.x | `15.5.9` |
| 16.0.x | `16.0.10` |
| 15 の先行の版 | `15.6.0-canary.60` |
| 16 の先行の版 | `16.1.0-canary.19` |

勧告 3 は、2026-01-26 に足された CVE-2026-23864 です。この表は React の勧告の上げ方の一覧から写しました。Next.js の勧告の本文では確かめていないので、WARN に留めます。

| 系列 | 直った版 |
|---|---|
| 15.0.x | `15.0.8` |
| 15.1.x | `15.1.12` |
| 15.2.x | `15.2.9` |
| 15.3.x | `15.3.9` |
| 15.4.x | `15.4.11` |
| 15.5.x | `15.5.10` |
| 16.0.x | `16.0.11` |
| 16.1.x | `16.1.5` |
| 15 の先行の版 | `15.6.0-canary.61` |

react-server-dom-* は、webpack・parcel・turbopack の 3 つです。どれも React の 2 つの勧告で確かめ、FAIL にします。

| 系列 | CVE-2025-55182 の直った版 | 2025-12-11 以降の勧告の直った版 |
|---|---|---|
| 19.0.x | `19.0.1` | `19.0.4` |
| 19.1.x | `19.1.2` | `19.1.5` |
| 19.2.x | `19.2.1` | `19.2.4` |

react と react-dom は、勧告の穴のある部品に名指しされていません。ただ、勧告の上げ方の命令は、3 つを並べて上げます。そこで next か react-server-dom-* を使うプロジェクトでは、react と react-dom も見ます。上の系列の直る前の版なら、WARN にします。

版は、package.json の版の指定の下限で比べます。`^15.1.0` なら 15.1.0 と見ます。同じ場所に package-lock.json があれば、入った版も読みます。`latest` や git の指定のように読めない版は、WARN にします。pnpm と yarn のロックファイルは読まず、その旨を INFO の 1 行で出します。

## 5. 文字の照合の決まり

react-next-check は、文字列の中身とコメントを空白に置き換えてから照合します。そのため、文字列とコメントの中の語では落ちません。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [認可] | アクションの本体に認可の呼び出しが無いか、データに触る行より後ろにある | 本体の頭の `await requireUser()`、`await auth()` |
| [検証] | 引数のあるアクションに、スキーマの parse か safeParse が無いか、データの後ろにある | `Input.safeParse(...)`。引数の無いアクション |
| [返り値] | `return db.…`、`return await prisma.…`（WARN） | `return { ok: true }` |
| [環境変数] | `"use client"` の中の `process.env.STRIPE_SECRET_KEY`、名前を書かない `process.env` | `process.env.NEXT_PUBLIC_SHOP`、`process.env.NODE_ENV` |
| [サーバー専用] | `"use client"` の中のデータベースの部品、node: と fs の部品、server-only と next/headers（FAIL）。db・dal・server の名の自前の部品（WARN） | 型だけの読み込み（import type）、Server Action のファイル |
| [server-only] | Next.js のプロジェクトで、データベースの部品か秘密の変数を読むのに server-only が無いファイル（WARN） | page や route などの入口のファイル、試験と設定のファイル |
| [innerHTML] | 値の式に sanitize の呼び出しが無い dangerouslySetInnerHTML | `DOMPurify.sanitize(html)` を値の式に書く。JSON-LD の `JSON.stringify(…).replace(/</g, …)` |
| [版] | 4 節の表の直る前の版（FAIL）。勧告 3 と react と react-dom（WARN） | 直った版以上の版 |

アクションと見なすのは 2 つです。1 つは `"use server"` のファイルで書き出す async の関数で、もう 1 つは本体の頭に `"use server"` を書いた関数です。書き出しの形は、`export async function`、`export const 名前 = async (…) =>`、`export { 名前 }` の 3 つを見ます。

認可の呼び出しとデータに触る書き方は、名前の一覧で見分けます。一覧は次の表のとおりです。

| 見なす物 | 名前 |
|---|---|
| 認可の呼び出し | auth、getSession、getServerSession、getCurrentUser、currentUser、requireUser、requireAuth、requireSession、requireRole、verifySession、getUser、authorize、assertCan、checkPermission、can で始まる名前 |
| データに触る書き方 | db、prisma、sql、knex、drizzle、pool、mongoose、redis、kv、supabase の呼び出しと fetch |

名前の違うプロジェクトでは、注釈で理由を書くか、一覧に名前を足すよう提案します。

[innerHTML] の消毒は、同じ式に書きます。変数に入れてから渡すと、消毒した値かを文字の照合で見分けられないからです。JSON-LD（検索のための構造化データ）は、Next.js の文書の書き方なら通します。

## 6. 許す注釈と、見分けられない書き方

許す注釈は `react-next-check-ok: <理由>` の形で、関数の宣言の行か、すぐ上のコメントだけの行に書きます。理由の無い注釈は効きません。許せる決まりは、[認可]・[検証]・[返り値]・[server-only] と、[サーバー専用] の WARN です。

```ts
// react-next-check-ok: 認可と検証は lib/posts.ts の removePost の中で行う
export async function removePostAction(postId: string): Promise<void> {
  await removePost(postId)
}
```

[環境変数]・[innerHTML]・[版] と、[サーバー専用] の FAIL には、許す注釈がありません。秘密がブラウザに出る書き方と消毒の無い HTML は、理由があっても通さないので、書き方か版を直します。

文字の照合なので、見分けられない書き方があります。次の 4 つは、レビューの人が読みます。

- 正規表現の字句（`/'/g` など）の中の引用符。その行の残りを文字列と見るので、同じ行の照合を飛ばす。
- JSX の地の文の引用符（Don't など）。同じく、その行の残りを文字列と見る。
- オブジェクトのメソッドの形で書いたアクション（`async create() {}`）。関数として拾わない。
- 別名で読み込んだ部品（`import * as d from 'drizzle-orm'` の d）。データに触る呼び出しと見ない。

## 7. 範囲と道具

範囲は 2 つで、古いコードで検査が数百件鳴るのを避けるため、既定は差分の行だけにしています。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

アクションと Route Handler の関数は、宣言から本体の終わりまでの行のどれかが差分にあれば、関数ごと見ます。本体の行を消して認可が抜けた変更も、そこで拾うためです。package.json は、差分に入った物と、差分のコードのファイルからいちばん近い物を、中身で読みます。

どちらの範囲でも、道筋に `fixtures` を含むファイルは見ません。試験の材料で、わざと決まりを破った負例を置くからです。node_modules・.next・build・dist・out と、型だけのファイル（.d.ts）も見ません。

外の道具は回しません。型の検査（tsc）と eslint は、typescript のスキルの ts-check が回すからです。出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行です。最後は `RESULT: PASS|FAIL react-next-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行で終わります。

## 8. 確かめた物と、確かめていない物

2026-12-06 に、出典の 7 つの文書の本文を開いて確かめました。版の値、アクションの守りの決まり、環境変数の埋め込みの決まり、JSON-LD の書き方が当たります。次の 4 つは、確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 勧告 3 の Next.js の直った版 | React の勧告の一覧にしか無く、15.4 と先行の版の値が一覧の中で食い違う（`15.4.10` と `15.4.11`）。高い方を採った | Next.js の勧告の一覧で CVE-2026-23864 の版を読む |
| `"use client"` の中の process.env.NODE_ENV が、ブラウザでも読めること | 環境変数の文書に、NODE_ENV の埋め込みの記述が無い | ビルドした JS で NODE_ENV の値を見る |
| 完成例の package.json の版（react 19.2.4、isomorphic-dompurify の 2.x）が npm にあること | 完成例は入れて動かさないので、取り寄せていない | 承認のあとで npm view を回す |
| 14.3 の canary の 77 より前の版の扱い | 勧告 2 は 14.x を 14.2.35 へと書くだけで、canary を名指さない。検査は、14 の安定版へ下げる FAIL にした | Next.js の勧告の GitHub の頁で、影響する版の範囲を読む |

## 出典

公開の文書から引き、どれも 2026-12-06 に読みました。2 つの React の勧告は、2026-01-26 の更新の版です。

- React の勧告（2025-12-03）。https://react.dev/blog/2025/12/03/critical-security-vulnerability-in-react-server-components
- React の勧告（2025-12-11）。https://react.dev/blog/2025/12/11/denial-of-service-and-source-code-exposure-in-react-server-components
- Next.js の勧告 CVE-2025-66478。https://nextjs.org/blog/CVE-2025-66478
- Next.js の勧告（2025-12-11）。https://nextjs.org/blog/security-update-2025-12-11
- Next.js「Data Security」。https://nextjs.org/docs/app/guides/data-security
- Next.js「Server Actions」。https://nextjs.org/docs/app/guides/server-actions
- Next.js「Environment Variables」。https://nextjs.org/docs/app/guides/environment-variables
- Next.js「JSON-LD」。https://nextjs.org/docs/app/guides/json-ld
