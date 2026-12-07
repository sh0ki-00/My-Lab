# 試験のファイルの見分け方

> **3 行でわかる要約**
> 1. tdd-check と code-check が、どのファイルを試験と見るかの決まりです。2 つの検査は同じ型を使います。
> 2. 型は、ファイルの名前の型と、置き場のディレクトリの型の 2 種類です。どちらかに当たれば試験です。
> 3. プロジェクトに合わない型を見つけたら、2 つの検査の TEST_PATH と、この表を一緒に直します。

## 1. 名前の型

言語ごとに、試験の道具が探すファイル名の型があります。次の表の型に当たるファイルは、置き場によらず試験と見ます。

| 型 | 言語 | 例 | 道具の慣習 |
|---|---|---|---|
| test_*.py | Python | test_cart.py | pytest の既定の探し方 |
| *_test.py | Python | cart_test.py | pytest の既定の探し方 |
| *.test.ts・*.test.js（.tsx・.jsx・.mjs・.cjs も） | JavaScript・TypeScript | cart.test.ts | Jest と Vitest の既定の探し方 |
| *.spec.ts・*.spec.js（同上） | JavaScript・TypeScript | cart.spec.ts | Jest・Vitest・Playwright（ブラウザの自動操作）の既定の探し方 |
| *-test.sh・*_test.sh・*.test.sh | シェル | route-test.sh | 社内の決め |
| test-*.sh | シェル | test-route.sh | 社内の決め |
| *Test.cs・*Tests.cs | C# | CartTests.cs | xUnit・NUnit・MSTest の試験のクラスの名付けの慣習 |

## 2. 置き場の型

試験だけを置くディレクトリの下のファイルは、名前によらず試験と見ます。試験の材料（fixtures）も、この置き場の下なら試験に数えます。

| 置き場 | 例 | 理由 |
|---|---|---|
| tests/ と test/ | tests/test_cart.py | Python と多くの言語の慣習 |
| \_\_tests\_\_/ | src/\_\_tests\_\_/cart.ts | Jest の既定の探し方 |
| spec/ | spec/cart_spec.rb | RSpec の慣習。言語によらず試験の置き場と見る |
| evals/ | skills/coding/evals/run.sh | このリポジトリの慣習。スキルの試験を置く |
| 名前が .Tests・.Test で終わるディレクトリ | Shop.Tests/DiscountFacts.cs | C# の試験のプロジェクトの慣習。名前は大文字と小文字を区別する |

## 3. 試験に数えない物

試験の型に当たらない、次の置き場のコードは「その他」です。tdd-check は実装にも試験にも数えません。

| 置き場 | 理由 |
|---|---|
| examples/ | 完成例。見本のコードで、動く実装ではない |
| templates/ | 雛形 |
| fixtures/（試験の置き場の外） | 試験の材料。code-check は、名指しで渡さない限り見ない |
| docs/ | 文書 |

スクリプトの中に自己試験（--selftest）を持つ検査は、スクリプトと試験が同じファイルです。このリポジトリでは、検査を直したら evals/ の試験も一緒に直します。
