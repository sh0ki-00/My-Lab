# 完成例: カートの支払額を、型で漏れを止めて書く

> **3 行でわかる要約**
> 1. 15 の決まりを守って書いた TypeScript と JavaScript の完成例です。カートの支払額を、会員かどうかで分けて計算します。
> 2. 外から来た値は unknown で受けて形を確かめます。状態は判別できるユニオンで分け、switch の漏れを never で止めます。
> 3. この置き場は `ts-check.sh --all` で FAIL 0・WARN 0 です。ただ、tsc は入っていないので回していません。

## 1. ファイルと決まりの対応

完成例は、tsconfig.json と package.json、4 つの ts のファイルと 1 つの js のファイルです。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../references/ts-rules.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `tsconfig.json` | 推す設定の全文。雛形と同じ | 1、11 |
| `package.json` | engines に長期サポートの版 24 を下限に書く。雛形と同じ | 12、13 |
| `src/cart.ts` | 支払額の計算。改善提案書の 12.2 節の「直したあと」の形 | 3、9、10 |
| `src/parse.ts` | 外から来た値を unknown で受けて、Cart に絞る | 2、4、7、15 |
| `src/config.ts` | API ごとの打ち切りの時間を satisfies で確かめる | 6 |
| `src/load.ts` | 取得の Promise を await し、先読みは catch で受ける | 8 |
| `src/receipt.js` | レシートの行を作る。1 行目の @ts-check と JSDoc の型で書く | 9、11、12 |

数値（打ち切りの 3000ms、割引の 10%）は架空です。決まり 14 の eslint の設定は、完成例に置かず、雛形 `../templates/eslint.config.mjs` だけに置きました。eslint の入った環境で完成例を検査すると、入っていない部品を読みに行って落ちるからです。

決まり 15 は、Zod を入れていないので、parse.ts の手書きの絞り込みで代えています。Zod を入れたプロジェクトでは、同じ形をスキーマに書き、safeParse で受けます。

## 2. 直す前と直したあと

直す前のコードは、any で受けて入れ子が 3 段あり、会員でない客に 0 円を返す不具合がありました。直したあとは、目印の欄 kind で形を分け、足し忘れを型で止めます。

```ts
// 直す前: any で受け、== で比べ、会員でない客は 0 円になる
function calc(data: any) {
  if (data) {
    if (data.items.length > 0) {
      if (data.type == "member") {
        return data.total * 0.9;
      }
    }
  }
  return 0;
}
```

直したあとの本体は `src/cart.ts` にあります。default の `const unreachable: never = cart;` が要です。Cart に 3 つ目の形を足し、case を書き忘れると、tsc がこの行で止めます。直す前のコードを ts-check に掛けると、[any] と [==] の 2 つで落ちます。

JavaScript の .js も、同じ考えで型を付けます。`src/receipt.js` の 1 行目は `// @ts-check` で、引数と返り値の型は JSDoc の `@param` と `@returns` に書きました。require ではなく export で書き出すので、[require] でも落ちません。

```js
// 直す前: 型が無く、require と module.exports で書いた .js
const path = require("node:path");
module.exports = { noticeFile: (dir) => path.join(dir, "notice.txt") };
```

この直す前のコードを新しいファイルとして足すと、[ts-check] と [require] の 2 つで落ちます。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。2026-12-06 にこの作業ツリーで回した出力で、tsc と eslint はどちらも無い環境でした。

```text
$ bash skills/typescript/scripts/ts-check.sh --all skills/typescript/examples
INFO [道具] tsc が入っていない。tsc --noEmit を回さず、文字の照合だけで判定する（入れるのは承認のあと）
INFO [道具] eslint の設定が無い。eslint を回さない
RESULT: PASS ts-check (FAIL 0、WARN 0、見た行 124、ファイル 5、範囲 全体)
```

型の誤りが無いことは、tsc を回すまで確かめられていません。確かめたのは、次の表の 3 つです。どれも `../evals/run.sh` が毎回確かめます。

| 確かめた物 | 結果 |
|---|---|
| 4 つの ts のファイルを Node.js 26 の型の削除で読み込む | 読み込めた |
| 会員の 300 円のカートの支払額 | 270 円 |
| receipt.js で作る合計の行 | 「合計: 270 円」 |
