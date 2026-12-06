# 完成例: 自分の投稿を書いて消す App Router の小さな画面

> **3 行でわかる要約**
> 1. Next.js の App Router で、ログインした人が自分の投稿を書いて消すだけの、小さな画面の完成例です。
> 2. Server Action は認可・検証・持ち主の条件・返り値の順に書き、データベースと秘密はデータの層だけが読みます。
> 3. 依存は入れず、動かしません。react-next-check と ts-check を --all で回し、どちらも PASS します。

## 目的

この完成例は、`../../references/react-next.md` の 10 の決まりが、実際のファイルでどう見えるかを示します。読み手は、React と Next.js で画面を作るフロントエンドの人と、そのレビューの人です。

## 全体の形

ファイルは 9 つで、サーバーだけで動く物と、ブラウザでも動く物に分かれます。次の図は、どのファイルがどれを読み込むかを示します。

```mermaid
flowchart LR
  page["app/posts/page.tsx（サーバー）"] --> dal["lib/dal.ts（server-only）"]
  page --> form["app/posts/new-post-form.tsx（use client）"]
  page --> body["app/posts/post-body.tsx（サーバー）"]
  form --> actions["app/posts/actions.ts（use server）"]
  page --> actions
  actions --> auth["lib/auth.ts（server-only）"]
  actions --> db["lib/db.ts（server-only）"]
  dal --> auth
  dal --> db
```

図の読み方: 左から右へ、読み込む向きに矢印を引いています。ブラウザでも動くのはフォームの 1 つだけで、フォームはアクションの参照だけを持ちます。

| ファイル | 動く場所 | 示す決まり |
|---|---|---|
| `app/posts/actions.ts` | サーバー（`"use server"`） | 2 認可、3 検証、4 返り値。deletePost は他人の投稿を黙って無視する |
| `app/posts/new-post-form.tsx` | ブラウザでも（`"use client"`） | 6 NEXT_PUBLIC_ の変数だけを読む。7 サーバー専用の部品を読み込まない |
| `app/posts/post-body.tsx` | サーバー | 8 dangerouslySetInnerHTML の値を同じ式で消毒する |
| `app/posts/page.tsx` | サーバー | 10 部品に渡すのは、データの層が作った DTO だけ |
| `lib/dal.ts` | サーバー（server-only） | 5 データの層。画面に要る欄だけを写す |
| `lib/auth.ts` | サーバー（server-only） | 2 認可の入口。見本は、どの token も通さない |
| `lib/db.ts` | サーバー（server-only） | 5 データベースの代わりの配列。本物では、ここだけを替える |
| `package.json` | なし | 1 next 16.0.11 と react 19.2.4 以上。勧告の直った版にそろえる |
| `tsconfig.json` | なし | typescript のスキルの 4 つの設定と、Next.js の @/ の道筋 |

## Server Action の読み方

createPost は、`requireUser()` で呼んだ人を決めてから、`NewPost.safeParse(...)` で FormData を確かめます。確かめが通ったら、呼んだ人の ID を書き手にして保存し、`{ ok: true }` だけを返します。保存した行を返さないので、書き手の ID や作った日時は画面に出ません。

deletePost は、引数の ID を `PostId.parse(...)` で確かめ、持ち主の条件で消します。他人の投稿と無い投稿は、どちらも何もせずに終わり、投稿があるかを教えません。

## 確かめ方

検査は 2 つで、どちらもこのディレクトリを --all で渡します。結果は次の表のとおりで、2026-12-06 に回しました。

| 命令 | 結果 |
|---|---|
| `bash skills/frontend/scripts/react-next-check.sh --all skills/frontend/examples/react-next` | PASS（FAIL 0、WARN 0、ファイル 7）。ロックファイルが無い旨の INFO が 1 行出る |
| `bash skills/typescript/scripts/ts-check.sh --all skills/frontend/examples/react-next` | PASS（FAIL 0、WARN 0）。tsc が無い旨の INFO が出る |

react-next-check の自己試験は、この完成例が FAIL も WARN も出さないことを毎回確かめます。

## やらないこと

この完成例には依存を入れず、ビルドも動かしもしません。入れない依存は next、react、zod、isomorphic-dompurify です。型の検査（tsc）と画面の試験も回していないので、型の誤りの有無と、画面の動きは確かめていません。認証の部品と本物のデータベースも持たないので、`lib/auth.ts` と `lib/db.ts` は置き換える前提の見本です。
