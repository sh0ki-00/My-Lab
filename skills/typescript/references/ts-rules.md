# TypeScript の決まり

> **3 行でわかる要約**
> 1. TypeScript と JavaScript の 10 の決まりと、推す設定の全文です。設定は tsconfig.json（型の検査の設定ファイル）に書きます。
> 2. 検査の ts-check は、既定で git diff の足した行だけを見ます。tsconfig.json だけは、差分ではなく中身を読みます。
> 3. 道具の tsc（TypeScript のコンパイラ）と eslint（静的検査の道具）は、入っていれば回します。無ければ、文字の照合だけで判定します。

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

## 2. 10 の決まり

決まりは 10 個で、改善提案書の 6.1 節の表と同じです。「検査」の列は、どこで落とすかを示します。文字の照合で落とせない決まりは、eslint の規則か、書く人とレビューの人の目で見ます。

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

決まり 1〜5 と 7 は、TypeScript のファイル（.ts、.tsx、.mts、.cts）に掛けます。決まり 7 の == と var だけは、JavaScript のファイル（.js、.jsx、.mjs、.cjs）にも掛けます。any・as・! は JavaScript の文法に無いので、JavaScript のファイルでは見ません。

## 3. 推す tsconfig.json

推す設定の全文です。雛形 `../templates/tsconfig.json` と完成例 `../examples/tsconfig.json` は、この全文と同じ中身で、ts-check の自己試験が 3 か所の一致を確かめます。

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
    "forceConsistentCasingInFileNames": true,
    "skipLibCheck": true
  },
  "include": ["src"]
}
```

設定ごとの理由は次の表のとおりです。決まり 1 の 4 つのほかは、本の第 12 章の設定か、社内の決めです。

| 設定 | 理由 | 出どころ |
|---|---|---|
| strict ほか 3 つ | 決まり 1 | 本の第 12 章、TSConfig Reference |
| target と module と moduleResolution | Node.js の ES モジュールに合わせる | 本の第 12 章 |
| rewriteRelativeImportExtensions | import に .ts を書き、書き出すときに .js へ直す。Node.js の型の削除と同じ書き方になる | 本の第 12 章 |
| erasableSyntaxOnly | 型を消すだけで動かない構文（enum など）を止める | 本の第 12 章のつまずき、TypeScript 5.8 の公開の記事 |
| verbatimModuleSyntax | 型だけの import に type を付けさせる | 本の第 12 章、社内の決め |
| noImplicitReturns と noImplicitOverride | return の書き忘れと、継承の上書きの見落としを止める | 社内の決め |
| skipLibCheck と forceConsistentCasingInFileNames | 外の型定義の誤りで止まらない。大文字と小文字の違うパスを止める | 本の第 12 章、社内の決め |

## 4. tsconfig.json の読み方

ts-check は、tsconfig.json を差分ではなく中身で読みます。読むのは 2 か所で、対象のディレクトリ直下と、差分の ts のファイルからいちばん近い所です。読み方の決めは次の 4 つで、どれも社内の決めです。

- 注釈（`//` と `/* */`）と末尾のカンマは外して読む。tsc も同じ書き方を受け付けるので、落とさない。
- extends の先は追わない。extends の先は node_modules の中にあることが多く、入っていない環境では読めないからです。そのため、決まり 1 の 4 つは、対象の tsconfig.json に直に書きます。
- 4 つのどれかが無ければ、WARN ではなく FAIL にする。extends の先で有効でも FAIL です。書いてあれば 1 行で確かめられ、書いていなければ判定できないからです。
- strict の一部を切る行も FAIL にする。noImplicitAny や strictNullChecks に false と書く行が、その例です。

ts のファイルから対象のディレクトリまで上っても tsconfig.json が無いときも、FAIL です。monorepo（1 つのリポジトリに複数のパッケージを置く形）では、パッケージごとの tsconfig.json を読みます。tsc も、見つけた tsconfig.json ごとに回します。

## 5. 文字の照合の決まり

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

理由のコメントは、同じ行の末尾か、すぐ上のコメントだけの行に書きます。中身のあるコメントなら理由と見なすので、書いた理由が正しいかはレビューで見ます。

## 6. 許す注釈の形

any・==・var をどうしても使うときは、`ts-check-ok: <理由>` の注釈を同じ行かすぐ上の行に書きます。理由の無い `ts-check-ok:` は効きません。例えば、外の型定義で any が要るときです。

```ts
// ts-check-ok: 外の型定義が any を求める（#12 で直す）
export type Handler = (...args: any[]) => void;
```

@ts-ignore には許す注釈がありません。型の誤りを許すときは @ts-expect-error に理由を書きます。@ts-expect-error は、許した誤りが直ると tsc が知らせるので、古い許しが残りません。

## 7. 範囲と道具

範囲は 2 つで、既定は差分の行だけです。古いコードで検査が数百件鳴るのを避けるためで、改善提案書の 14 章の落とし穴への手当てです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

tsc は、tsconfig.json があり、`node_modules/.bin/tsc` か PATH に tsc があれば `tsc --noEmit` で回します。差分の範囲では、足した行に当たる誤りだけを FAIL にし、外の誤りは件数を INFO の 1 行で出します。eslint を回すのは、設定ファイル（eslint.config.* か .eslintrc*）と道具の両方があるときだけです。どちらの道具も、無ければその旨を INFO の 1 行で出し、文字の照合だけで判定します。道具を入れるのは、依頼者の承認のあとです。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と `WARN` と `INFO` の行で、最後は `RESULT: PASS|FAIL ts-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の行です。

## 出典

本の章と、公開の文書から引きました。

- 『JavaScript・TypeScript 実力教科書』（技術評論社）。第 1 章、第 5 章、第 8〜10 章、第 12 章。
- TypeScript TSConfig Reference。https://www.typescriptlang.org/tsconfig/
- TypeScript Handbook「Narrowing」。https://www.typescriptlang.org/docs/handbook/2/narrowing.html
- TypeScript 3.9、4.9、5.8 の公開の記事。https://devblogs.microsoft.com/typescript/
- typescript-eslint の規則の文書。https://typescript-eslint.io/rules/
