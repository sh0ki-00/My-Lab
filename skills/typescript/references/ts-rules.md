# TypeScript と JavaScript の決まり

> **3 行でわかる要約**
> 1. TypeScript と JavaScript の 15 の決まりと、推す設定の全文です。設定は tsconfig.json（型の検査の設定ファイル）と package.json に書きます。
> 2. 検査の ts-check は、既定で git diff の足した行だけを見ます。tsconfig.json と package.json だけは、差分ではなく中身を読みます。
> 3. 道具は tsc（TypeScript のコンパイラ）と eslint（静的検査の道具）で、PATH にあれば回します。無ければ、文字の照合だけで判定します。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| strict | 厳しい型の検査をまとめて入れる設定。noImplicitAny や strictNullChecks などを含む |
| unknown | 何が入っているか分からない値の型。使う前に型の絞り込みが要る |
| 型の絞り込み | typeof や in、目印の欄で調べて、ユニオンの範囲を狭めること |
| 判別できるユニオン | 共通の目印の欄（kind など）で、どの形かを型の上で見分けられる型の組 |
| 型の断言 | `as` で、コンパイラに型を言い張ること。中身は確かめない |
| 非 null の断言 | 値の後ろの `!` で、null と undefined でないと言い張ること |
| satisfies | 値が型に合うかを確かめ、値の細かい型は残す書き方 |
| 投げっぱなしの Promise | await も catch もしない Promise。失敗が誰にも届かない |
| JSDoc | `/** ... */` の形のコメント。.js のファイルでは、ここに書いた型を tsc が読む |
| @ts-check | .js の 1 行目に置くコメント。そのファイルだけ tsc が型の誤りを知らせる |
| checkJs | tsconfig.json の設定。プロジェクトの全部の .js に @ts-check を置いたのと同じになる |
| CommonJS | require と module.exports で読み書きする、Node.js の古いモジュールの形 |
| ES モジュール | import と export で読み書きする、JavaScript の標準のモジュールの形 |
| engines | package.json の欄。動かす Node.js の版の範囲を書く |
| 長期サポート | LTS（Long-Term Support）。重い不具合の直しが長く続く版。本番では、この版だけを使う |
| スキーマ | 値の形を書いた定義。Zod（入力の検証の部品）などが、これで外の値を確かめる |
| strictTypeChecked | typescript-eslint（eslint で TypeScript を見る部品）の、型の情報を使う厳しい設定 |

## 2. 15 の決まり

1〜10 は改善提案書の 6.1 節の表と同じです。11〜14 は調査報告書の 11-2 節、15 は 12-3 節から足しました。「検査」の列は、どこで落とすかを示します。文字の照合で落とせない決まりは、道具の規則か、書く人とレビューの人の目で見ます。

| # | 決まり | 出どころ | 検査 |
|---|---|---|---|
| 1 | tsconfig で strict・noUncheckedIndexedAccess・exactOptionalPropertyTypes・noFallthroughCasesInSwitch を有効にする | JavaScript・TypeScript 実力教科書 第 12 章、TSConfig Reference | ts-check の [tsconfig] |
| 2 | any を使わない。外から来る値は unknown で受け、検証か型の絞り込みを通す | 同 第 8 章と第 10 章、TypeScript Handbook | ts-check の [any] |
| 3 | 状態は判別できるユニオンで表し、switch の最後で never に代入して漏れを型で止める | 同 第 10 章、Handbook「Narrowing」 | ts-check の [switch の漏れ]（WARN） |
| 4 | 型の断言（as）と非 null の断言（!）は、理由のコメント無しに使わない | 同 第 8 章、Handbook | ts-check の [as] と [非 null] |
| 5 | @ts-ignore を使わない。要るときは @ts-expect-error と理由を書く | TypeScript 3.9 の公開の記事 | ts-check の [ts-ignore] と [ts-expect-error] |
| 6 | 設定の値は satisfies で型を確かめ、値の細かい型を残す | TypeScript 4.9 の公開の記事 | 人の確認 |
| 7 | == と != を使わず、=== と !== を使う。var を使わず、const を既定にする | 同 第 1 章 | ts-check の [==] と [var] |
| 8 | Promise を投げっぱなしにしない。await するか、catch を付ける | 同 第 5 章、typescript-eslint「no-floating-promises」 | eslint の規則（入っていれば） |
| 9 | 引数と返り値の配列とオブジェクトは readonly を既定にする | 同 第 9 章 | 人の確認 |
| 10 | 公開する関数には返り値の型を書く | typescript-eslint「explicit-module-boundary-types」 | eslint の規則（入っていれば） |
| 11 | 新しい .js には 1 行目に `// @ts-check` を置き、型は JSDoc で書く | TypeScript Handbook「JS Projects Utilizing TypeScript」 | ts-check の [ts-check] |
| 12 | モジュールは import と export で書く。require と module.exports を新しく書かない | Node.js の文書「Modules: ECMAScript modules」 | ts-check の [require] |
| 13 | Node の版を package.json の engines に書き、長期サポートの版を下限にする | Node.js の公開の予定表 | ts-check の [engines] |
| 14 | eslint は、型の情報を使う厳しい設定 strictTypeChecked で回す | typescript-eslint「Linting with Type Information」 | 雛形 `../templates/eslint.config.mjs` と人の確認 |
| 15 | 外から来た値は、境界で 1 回だけ Zod などのスキーマで検証し、型はスキーマから作る | Zod の文書「Basic usage」 | 人の確認 |

決まりを掛けるファイルは、次の表のとおりです。TypeScript のファイルは .ts・.tsx・.mts・.cts を指し、JavaScript のファイルは .js・.jsx・.mjs・.cjs を指します。

| 決まり | TypeScript | JavaScript |
|---|---|---|
| 1〜4 と 6、9、10 | 掛ける | 掛けない（any・as・! は JavaScript の文法に無い） |
| 5（@ts-ignore と @ts-nocheck） | 掛ける | 掛ける。@ts-check の付いたファイルも tsc が見るため |
| 7（== と var） | 掛ける | 掛ける |
| 11（@ts-check） | 掛けない | 新しく足したファイルだけに掛ける |
| 12（require） | 掛ける（`import x = require("y")` も落とす） | 掛ける |
| 13〜15 | プロジェクトに掛ける | プロジェクトに掛ける |

決まり 11 の JSDoc は、ts-check では見ません。@ts-check を置けば、型の分からない引数を tsc が知らせるからです。決まり 15 の検証は、どこが境界かを文字で決められないので、人が見ます。境界は、リクエストの本文・環境変数・ファイル・外の API の応答の 4 つです。Zod では、検証に safeParse を使い、型は `z.infer` でスキーマから作ります。部品を入れていないプロジェクトでは、完成例の parse.ts のような手書きの絞り込みで代えます。部品を入れるのは、依頼者の承認のあとです。

## 3. 推す設定の全文

推す tsconfig.json の全文です。雛形 `../templates/tsconfig.json` と完成例 `../examples/tsconfig.json` は、この全文と同じ中身で、ts-check の自己試験が 3 か所の一致を確かめます。

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,
    "noFallthroughCasesInSwitch": true,
    "noImplicitReturns": true,
    "noImplicitOverride": true,
    "verbatimModuleSyntax": true,
    "erasableSyntaxOnly": true,
    "rewriteRelativeImportExtensions": true,
    "allowJs": true,
    "checkJs": true,
    "forceConsistentCasingInFileNames": true,
    "skipLibCheck": true
  },
  "include": ["src"]
}
```

推す package.json の全文です。雛形 `../templates/package.json` と完成例 `../examples/package.json` も同じ中身で、自己試験が一致を確かめます。

```json
{
  "name": "sample-app",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "engines": {
    "node": ">=24"
  }
}
```

設定ごとの理由は次の表のとおりです。決まりの番号の無い行は、本の第 12 章の設定か、社内の決めです。

| 設定 | 理由 | 出どころ |
|---|---|---|
| strict ほか 3 つ | 決まり 1 | 本の第 12 章、TSConfig Reference |
| target と module と moduleResolution | Node.js の ES モジュールに合わせる | 本の第 12 章 |
| rewriteRelativeImportExtensions | import に .ts を書き、書き出すときに .js へ直す。Node.js の型の削除と同じ書き方になる | 本の第 12 章 |
| erasableSyntaxOnly | 型を消すだけで動かない構文（enum など）を止める | 本の第 12 章のつまずき、TypeScript 5.8 の公開の記事 |
| verbatimModuleSyntax | 型だけの import に type を付けさせる | 本の第 12 章、社内の決め |
| allowJs と checkJs | src の .js も tsc が JSDoc の型で見る。決まり 11 をプロジェクトの全部に掛けるのと同じ | TSConfig Reference「checkJs」 |
| noImplicitReturns と noImplicitOverride | return の書き忘れと、継承の上書きの見落としを止める | 社内の決め |
| skipLibCheck と forceConsistentCasingInFileNames | 外の型定義の誤りで止まらない。大文字と小文字の違うパスを止める | 本の第 12 章、社内の決め |
| package.json の type が module | .js を ES モジュールとして読ませる。決まり 12 | Node.js の文書 |
| package.json の engines.node が >=24 | 決まり 13。22 も長期サポートだが、今ある長期サポートの中で最も古く、先に終わる | Node.js の公開の予定表、社内の決め |

eslint の設定は、雛形 `../templates/eslint.config.mjs` を写します。入れる設定は strictTypeChecked と stylisticTypeChecked です。型の情報は、projectService で読ませます。projectService は、ファイルごとに tsconfig.json を探し、型を読む仕組みです。この雛形は、typescript-eslint の文書の断片から組み立てた物です。eslint を入れて回したことは、まだありません。

## 4. tsconfig.json の読み方

ts-check は、tsconfig.json を差分ではなく中身で読みます。読むのは 2 か所で、対象のディレクトリ直下と、差分の ts のファイルからいちばん近い所です。読み方の決めは次の 4 つで、どれも社内の決めです。

- 注釈（`//` と `/* */`）と末尾のカンマは外して読む。tsc も同じ書き方を受け付けるので、落とさない。
- extends の先は追わない。extends の先は node_modules の中にあることが多く、入っていない環境では読めないからです。そのため、決まり 1 の 4 つは、対象の tsconfig.json に直に書きます。
- 4 つのどれかが無ければ、WARN ではなく FAIL にする。extends の先で有効でも FAIL です。書いてあれば 1 行で確かめられ、書いていなければ判定できないからです。
- strict の一部を切る行も FAIL にする。noImplicitAny や strictNullChecks に false と書く行が、その例です。

ts のファイルから対象のディレクトリまで上っても tsconfig.json が無いときも、FAIL です。monorepo（1 つのリポジトリに複数のパッケージを置く形）では、パッケージごとの tsconfig.json を読みます。tsc も、見つけた tsconfig.json ごとに回します。

決まり 11 を判定するときは、いちばん近い tsconfig.json と jsconfig.json の checkJs も読みます。どちらかで checkJs が true なら、新しい .js に @ts-check を求めません。TSConfig Reference が、checkJs は全部の .js に @ts-check を置くのと同じだと書いているからです。

## 5. package.json の読み方と、長期サポートの版の決め方

ts-check は、package.json も差分ではなく中身で読みます。読むのは、対象のディレクトリ直下と、差分のファイルからいちばん近い物です。

- JSON として読めないときと、engines.node が無いか空のときは、FAIL にする。
- engines.node の範囲を `||` で分け、それぞれの下限の版を取る。どれか 1 つでも、下の表で FAIL なら FAIL にする。
- ファイルから対象のディレクトリまで上っても package.json が無いときは、FAIL ではなく WARN にする。package.json の無い 1 本のスクリプトを許すためです。

下限の版の取り方は、範囲の書き方で決まり、`>=24`・`^24.1.0`・`~24.1`・`24.x`・`24` の下限はどれも 24 です。`22 - 26` のような幅では、左の 22 を下限にします。`<24` や `*` のように下限の無い範囲は、古い版まで許してしまうので FAIL にします。

長期サポートの版の決め方は、Node.js の公開の予定表（https://nodejs.org/en/about/releases/ 。2026-12-06 に読んだ）に従います。予定表は、26 までは偶数の版だけが長期サポートになり、奇数の版は 6 か月で終わると書いています。27 からは毎年 1 つの版を出し、どの版も 6 か月の Current（新しい機能を入れる期間）のあとに長期サポートへ入ります。長期サポートは、重い不具合の直しを合わせて 30 か月続けるのが目安です。本番では、長期サポートの版だけを使うよう求めています。

| 下限の版 | 判定 | 理由 |
|---|---|---|
| 21 以下 | FAIL | 予定表で、長期サポートが終わっている（20 も 2026-03 に終わった） |
| 23 と 25 | FAIL | 奇数の版で、長期サポートにならない |
| 22、24、26 | 通す | 2026-12-06 の予定表で、長期サポート |
| 27 以上 | WARN | 2026-12-06 の予定表では、27 は Alpha（試しの版）で、まだ長期サポートでない |

表の境目は、ts_check.py の 4 つの定数に書いてあります。1 つ目は読んだ日の NODE_SCHEDULE_DATE、2 つ目は最も古い長期サポートの NODE_OLDEST_LTS です。3 つ目は最も新しい長期サポートの NODE_NEWEST_LTS、4 つ目は偶数だけの時代の終わりの NODE_LAST_ODD_EVEN です。予定表で版が長期サポートに入るか終わったら、4 つの定数とこの表を一緒に直します。27 以上を FAIL にせず WARN に留めるのは、表が古いままでも、新しい長期サポートの版を落とさないためです。

## 6. 文字の照合の決まり

文字の照合は、コメント・文字列・テンプレート文字列・正規表現の中を空白に置き換えてから行います。そのため、`// any は使わない` や `"a == b"` では落ちません。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [any] | 型の位置の any（`x: any`、`Array<any>`、`as any`） | 名前としての any（`{ any: 1 }`、`obj.any`、`const any`） |
| [as] | 理由のコメントの無い `as T` | `as const`、import と export の別名（`a as b`、`* as ns`） |
| [非 null] | 理由のコメントの無い `x!.y`、`f(x!)`、`x![0]`、`return x!;` | `!x`（否定）、`x !== y` |
| [==] | `==` と `!=` | `===` と `!==` |
| [var] | `var x` | `declare var`（型の宣言の中） |
| [ts-ignore] | コメントの頭の `@ts-ignore` と `@ts-nocheck` | コメントの途中で語に触れるだけの文 |
| [ts-expect-error] | 頭の `@ts-expect-error` のあとに理由が無い | `@ts-expect-error 古い型定義の誤り（#13）` |
| [switch の漏れ] | 本体に never の無い switch（WARN） | default で `const unreachable: never = x` に代入する switch |
| [require] | `require("x")`、`module.exports = …`、`exports.name = …`、`import x = require("y")` | `obj.require("x")`、`createRequire` の名前、コメントと文字列の中の語 |
| [ts-check] | 新しく足した .js の先頭のコメントに `@ts-check` が無い | 1 行目の `#!` の次の行の `// @ts-check`、checkJs が有効な設定の下の .js |

理由のコメントは、同じ行の末尾か、すぐ上のコメントだけの行に書きます。中身のあるコメントなら理由と見なすので、書いた理由が正しいかはレビューで見ます。

[ts-check] は、差分の範囲では、新しく足した .js だけを FAIL にします。新しいファイルと見なすのは、分岐点から足したファイルと、git に入っていないファイルです。古い .js に行を足しても落としません。`--all` では新旧を分けられないので、@ts-check の無い .js を WARN にします。

## 7. 許す注釈の形

any・==・var・require をどうしても使うときは、`ts-check-ok: <理由>` の注釈を同じ行かすぐ上の行に書きます。理由の無い `ts-check-ok:` は効きません。例えば、外の型定義で any が要るときです。

```ts
// ts-check-ok: 外の型定義が any を求める（#12 で直す）
export type Handler = (...args: any[]) => void;
```

@ts-ignore には許す注釈がありません。型の誤りを許すときは @ts-expect-error に理由を書きます。@ts-expect-error は、許した誤りが直ると tsc が知らせるので、古い許しが残りません。[ts-check] と [engines] にも許す注釈はありません。ファイルの 1 行目か、package.json を直します。

## 8. 範囲と道具

範囲は 2 つで、既定は差分の行だけです。古いコードで検査が数百件鳴るのを避けるためで、改善提案書の 14 章の落とし穴への手当てです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

どちらの範囲でも、対象から見た道筋に `fixtures` を含むファイルは見ません。試験の材料で、わざと決まりを破った負例を置くからです。node_modules・dist・build・coverage も見ません。

道具は、PATH からだけ探します。対象のツリーの `node_modules/.bin` の tsc と eslint は動かしません。他人の PR を検査するとき、PR の中に置かれた実行ファイルが動いてしまうからです。同じ理由で、PATH のうち相対の道筋（`.` や `node_modules/.bin`）と、対象のツリーに入る道筋も外して探します。

| 道具 | 回す条件 | 回し方 |
|---|---|---|
| tsc | tsconfig.json があり、PATH に tsc がある | 見つけた tsconfig.json ごとに `tsc --noEmit --pretty false -p <ディレクトリ>` |
| eslint | 設定ファイル（eslint.config.* か .eslintrc*）があり、PATH に eslint がある | `eslint --format json <対象のファイル>` |

eslint は、対象の eslint.config.* を読み込んで動かします。設定ファイルは JavaScript なので、中のコードも動きます。設定が読み込む部品は、対象の node_modules から探されます。そのため、他人の PR では、先に eslint.config.* と package.json の差分を読んでから回します。

差分の範囲で FAIL になるのは、足した行に当たる指摘だけです。差分の外の tsc の誤りは、件数を INFO の 1 行で出します。どちらの道具も、無ければその旨を INFO の 1 行で出し、文字の照合だけで判定します。道具を入れるのは、依頼者の承認のあとです。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行で、最後は `RESULT: PASS|FAIL ts-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行です。

## 9. 確かめた物と、確かめていない物

2026-12-06 に、次の 5 つを公開の文書で確かめました。

- Node.js の予定表の版ごとの状態と、27 からの毎年の長期サポート。
- TypeScript Handbook の、1 行目の `// @ts-check` と JSDoc の型。
- TSConfig Reference の、checkJs が全部の .js の @ts-check と同じになること。
- typescript-eslint の strictTypeChecked と projectService の名前。
- Zod の parse・safeParse・z.infer の名前。

次の物は、確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| 長期サポートの版ごとの終わる日 | 予定表の表の日付は「最後に更新した日」で、終わる日と書いていない | 予定表の各版の行か、Node.js の Release のリポジトリの予定を読む |
| `../templates/eslint.config.mjs` がそのまま動くか | 文書の断片から組み立てた。eslint と typescript-eslint が手元に無い | 承認のあとで 2 つを入れ、完成例の置き場で eslint を回す |
| 完成例の receipt.js が tsc の型の検査を通るか | tsc が手元に無い | 承認のあとで tsc を入れ、`tsc --noEmit -p skills/typescript/examples` を回す |
| 決まり 12 の Node.js の文書の節の名前 | Node.js のモジュールの文書のページを開いていない | Node.js の文書「Modules: ECMAScript modules」を読む |

道具の出力の読み方は、本物の tsc では確かめていません。自己試験は、決まった出力を返す代わりの tsc で確かめます。

## 出典

本の章と、公開の文書から引きました。11〜15 の決まりの出典の参照日は、どれも 2026-12-06 です。

- 『JavaScript・TypeScript 実力教科書』（技術評論社）。第 1 章、第 5 章、第 8〜10 章、第 12 章。
- TypeScript TSConfig Reference。https://www.typescriptlang.org/tsconfig/
- TypeScript Handbook「Narrowing」。https://www.typescriptlang.org/docs/handbook/2/narrowing.html
- TypeScript Handbook「JS Projects Utilizing TypeScript」。https://www.typescriptlang.org/docs/handbook/intro-to-js-ts.html
- TypeScript 3.9、4.9、5.8 の公開の記事。https://devblogs.microsoft.com/typescript/
- typescript-eslint の規則の文書。https://typescript-eslint.io/rules/
- typescript-eslint「Linting with Type Information」。https://typescript-eslint.io/getting-started/typed-linting/
- Node.js の公開の予定表「Node.js Releases」。https://nodejs.org/en/about/releases/
- Node.js の文書「Modules: ECMAScript modules」。https://nodejs.org/api/esm.html
- Zod の文書「Basic usage」。https://zod.dev/basics
