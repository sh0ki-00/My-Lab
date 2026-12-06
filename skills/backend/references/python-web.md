# Python の Web のフレームワークの決まり

> **3 行でわかる要約**
> 1. FastAPI（Python の Web のフレームワーク）を主に、Django も含めた 10 の決まりです。調査報告書の 12-3 節の L が元です。
> 2. 検査の pyweb-check は、既定で git diff の足した行だけを、構文木で読みます。
> 3. 型ヒントと Any の決まりは python のスキルが持ちます。ここでは繰り返さず、Web の書き方だけを見ます。

## 1. 用語

決まりに出る語を、先にまとめます。2 回目からは説明を省きます。

| 用語 | 意味 |
|---|---|
| 経路の関数 | `@app.get(…)` のようなデコレーターを付けた関数。1 つの URL と HTTP の動詞を受け持つ |
| Pydantic | 外から来た値を検証して、型の付いたモデルにするライブラリ。FastAPI は入力と応答の両方に使う |
| response_model | 経路のデコレーターに書く、応答の形のモデル。返り値の型より先に効く |
| pydantic-settings | 環境変数から設定を読むライブラリ。`BaseSettings` を継いだクラスに欄を書く |
| SecretStr | 秘密の値を包む Pydantic の型。ログや repr（値の文字の表し方）に中身が出ない |
| イベントループ | async def の関数を 1 本の流れで順に進める仕組み。止まる呼び出しが 1 つあると、全部の要求が待つ |
| CORS | 別の origin（スキーム・ホスト・ポートの組）のページから、ブラウザが API を呼ぶための許可 |
| 束縛の引数 | SQL の中に値を書かず、`%s` の印と別の引数で渡す書き方。Django の文書は params と呼ぶ |

## 2. 10 の決まり

決まりは 10 個です。「検査」の列は、どこで落とすかを示します。「ruff の規則」の列には、同じ誤りを落とす ruff（Python の静的検査の道具）の番号を書きました。

| # | 決まり | 出どころ | ruff の規則 | 検査 |
|---|---|---|---|---|
| 1 | 経路の関数の引数は、Pydantic のモデルで受ける。`dict`・Any・object と、生の `request.json()` で受けない | FastAPI の文書（Request Body）、Pydantic の文書 | なし | pyweb-check の [入力] |
| 2 | 経路の関数には、返り値の型か response_model を書く。型は Pydantic のモデルにし、`dict` にしない | FastAPI の文書（Response Model） | FAST001 | pyweb-check の [応答] |
| 3 | `FastAPI(debug=True)` と、Django の settings の `DEBUG = True` を書かない | FastAPI の文書、Django の Deployment checklist | なし | pyweb-check の [debug] |
| 4 | async def の中で、止まる呼び出しをしない。止まる部品を使う経路は def で書く | FastAPI の文書（Concurrency and async / await）、ruff の規則の文書 | ASYNC210、ASYNC212、ASYNC221、ASYNC251 | pyweb-check の [非同期] |
| 5 | CORSMiddleware で、`allow_origins` の `*` と `allow_credentials=True` を組まない | FastAPI の文書（CORS） | なし | pyweb-check の [CORS]（`*` だけは WARN） |
| 6 | 秘密を文字で直書きしない。環境変数から読み、既定値に秘密を置かない | Django の Deployment checklist、FastAPI の文書（Settings） | S105、S106 | pyweb-check の [秘密] |
| 7 | FastAPI の設定は pydantic-settings の BaseSettings に集め、秘密の欄は SecretStr にする | FastAPI の文書（Settings）、pydantic-settings の文書 | なし | pyweb-check の [設定]（WARN） |
| 8 | Django の `ALLOWED_HOSTS` に `*` を置かない | Django の Deployment checklist | なし | pyweb-check の [ALLOWED_HOSTS] |
| 9 | Django の `csrf_exempt` は、外から署名つきで呼ばれる口だけに使い、理由を書く | Django の CSRF の文書 | なし | pyweb-check の [CSRF]（WARN） |
| 10 | `raw()`・`extra()`・`cursor.execute()`・`RawSQL` に、組み立てた SQL を渡さない。値は params で渡す | Django の文書（Performing raw SQL queries、QuerySet API） | S608 | pyweb-check の [SQL]（`extra()` は WARN） |

決まり 1 の入力のモデルには、`model_config = ConfigDict(extra="forbid")` を書くよう勧めます。Pydantic は既定で知らない欄を黙って捨てるので、呼び手の綴りの誤りに気づけません。この点は人の確認で、検査はしません。

決まり 2 は、応答の欄を絞るための決まりです。FastAPI は、返り値の型か response_model に無い欄を応答から落とします。DB の行をそのまま返しても、原価やパスワードの欄が外に出ません。`dict` の型では、この絞り込みが効きません。

決まり 4 で見る「止まる呼び出し」は 5 つあります。requests（HTTP を呼ぶライブラリ）と httpx の関数、time.sleep、urlopen、subprocess です。FastAPI は、def の経路をスレッドの側で動かします。止まる部品を使うなら、async def ではなく def で書きます。

決まり 6 と 8 は、Django の Deployment checklist（配る前の確認の一覧）に沿います。一覧には、`os.environ["SECRET_KEY"]` で鍵を読む例があります。ALLOWED_HOSTS の `*` は、Host の見出しを自分で確かめるときだけ許されます。

## 3. FastAPI の型

FastAPI の小さなアプリの型は、雛形 `../templates/python-web/main.py` と `../templates/python-web/settings.py` にあります。完成例は `../examples/python-web/` で、説明は `../examples/python-web/pyweb-example.md` にあります。

| 部品 | 書き方 |
|---|---|
| 入力 | 引数に Pydantic のモデルを書く。依存（Depends）で受ける値は、`Annotated[型, Depends(関数)]` の形にする |
| 応答 | 返り値の型にモデルを書く。中身の無い 204 は `-> None` と `response_model=None` |
| 設定 | `BaseSettings` を継いだ Settings を作り、`@lru_cache` を付けた get_settings で 1 回だけ読む。経路には Depends で渡す |
| 秘密 | 欄の型を SecretStr にし、既定値を置かない。環境変数が無ければ、起動の時に止まる |
| CORS | `allow_origins` は設定から読んだ一覧にする。`allow_methods` と `allow_headers` も、使う物だけを並べる |
| 文書の画面 | `openapi_url` を設定から読み、本番では None にする。None にすると、/docs と /redoc も消える |
| 外の API | async def の中では `httpx.AsyncClient` を await で使い、timeout を付ける |

試験では `app.dependency_overrides` で get_settings を差し替えます。設定を Depends で渡すのは、この差し替えのためです。

## 4. Django の設定

Django の設定は、配る前に `python manage.py check --deploy` で確かめます。Deployment checklist の項目の一部は、この命令が機械で見ます。pyweb-check が見るのは、そのうち 3 つだけです。

| 設定 | 決まり | pyweb-check |
|---|---|---|
| SECRET_KEY | 大きな乱数にし、環境変数かファイルから読む。入れ替えは SECRET_KEY_FALLBACKS で行う | 直書きを [秘密] で落とす |
| DEBUG | 本番では必ず False。環境変数から読む | `DEBUG = True` を [debug] で落とす |
| ALLOWED_HOSTS | 受けるホストの名前を並べる | `*` を [ALLOWED_HOSTS] で落とす |
| SESSION_COOKIE_SECURE と CSRF_COOKIE_SECURE | HTTPS を整えたあとで True にする | 見ない（check --deploy が見る） |

[debug] の `DEBUG = True` は、settings と見なしたファイルだけで落とします。settings と見なすファイルは 3 種類です。名前が settings のファイルと、settings というディレクトリの下のファイルが、まず当たります。INSTALLED_APPS か ROOT_URLCONF を書いたファイルも当たります。開発の手元だけで読む設定には、理由の注釈を付けます。

## 5. 構文木の照合の決まり

pyweb-check は、Python の標準の ast（構文木を作る部品）で読むので、文字列とコメントの中の `debug=True` や `requests.get(url)` では落ちません。Python として読めないファイルは、[構文] の FAIL になります。`import requests as rq` や `from time import sleep` の別名も、元の名前に戻して見ます。

| 決まり | 落とす書き方 | 落とさない書き方 |
|---|---|---|
| [入力] | 経路の関数の `body: dict`、`body: Any`、`request.json()` | `body: OrderCreate`、`Annotated[dict, Depends(f)]`、`request.body()` |
| [応答] | 返り値の型も response_model も無い経路、`-> dict[str, int]` | `-> OrderOut`、`-> list[OrderOut]`、`response_model=None` |
| [debug] | `FastAPI(debug=True)`、settings の `DEBUG = True` | `FastAPI(debug=False)`、`DEBUG = os.environ.get(…) == "1"` |
| [非同期] | async def の中の `requests.get`、`httpx.post`、`time.sleep`、`urlopen`、`subprocess.run` | def の中の同じ呼び出し、async def の中の関数の中の関数 |
| [CORS] | `allow_origins=["*"]` か `allow_origin_regex=".*"` と、`allow_credentials=True`（FAIL）。`*` だけ（WARN） | 並べた origin の一覧、設定から読んだ一覧 |
| [秘密] | 秘密の名前への文字の代入、`os.getenv("API_TOKEN", "dev")`、パスワード入りの接続の文字列、`password="…"` の引数 | 空の文字列、`TOKEN_HEADER = "Authorization"` のような名前の末尾が header・url・env などの物 |
| [設定] | BaseSettings の秘密の欄が str（WARN）。FastAPI のファイルで os.environ を直に読む（WARN） | SecretStr の欄、pydantic-settings を読み込むファイル |
| [ALLOWED_HOSTS] | `ALLOWED_HOSTS = ["*"]`、`ALLOWED_HOSTS += ["*"]` | ホストの名前の一覧、環境変数から読んだ一覧 |
| [CSRF] | `@csrf_exempt` と `csrf_exempt(view)`（WARN） | `@csrf_protect`、デコレーターの無いビュー |
| [SQL] | f 文字列・`%`・`+`・`.format()` で作った SQL を、raw・execute・executemany・RawSQL・extra に渡す。同じ関数の中で変数に作ってから渡すのも落とす | `cursor.execute(SQL, [値])`、決まった文字列どうしの `+` |

秘密と見なす名前は、次の語を含む名前です。secret・password・passwd・pwd・token・api_key・private_key・credential が当たります。ただ、末尾が env・name・header・url・path などの名前は見ません。値が秘密ではなく、変数の名前や見出しの名前だからです。

## 6. 許す注釈の形

許す注釈は `pyweb-check-ok: <理由>` の形で、同じ行の末尾か、すぐ上のコメントだけの行に書きます。経路の関数では、デコレーターの並びの上にも書けます。理由の無い `pyweb-check-ok:` は効きません。

```python
DEBUG = True  # pyweb-check-ok: 開発の手元だけで読む設定のため
```

[CORS] の FAIL と [SQL] の FAIL には、許す注釈がありません。`*` と資格情報の組はブラウザが応答を捨てるので、動く理由がありません。組み立てた SQL は、params に書き直せば通ります。ほかの決まりと WARN は、理由を書けば通ります。

## 7. 範囲と道具

範囲は 2 つで、手本の py-check と同じです。

| 範囲 | 指し方 | 見る行 |
|---|---|---|
| 差分（既定） | `--base <ブランチ>`（既定は main） | ブランチと HEAD の分岐点からの、足した行と変えた行。commit 前の変更と、git に入っていない新しいファイルの全行も含む |
| 全体 | `--all` | ディレクトリの全部の行。git の外のディレクトリでも動く |

道筋に `fixtures` を含むファイルは、どちらの範囲でも見ません。`.venv`・`node_modules`・`build`・`dist` の下も同じです。経路の関数の決まりは、fastapi か starlette を読み込むファイルにだけ掛けます。

道具は ruff の 1 つです。PATH にあれば `ruff check --isolated --select ASYNC,FAST,DJ,S608` で回し、足した行に当たる指摘だけを FAIL にします。`--isolated` で対象の設定ファイルを読まないので、他人の PR の設定に左右されません。対象の `.venv/bin` の物は動かしません。無ければ INFO の 1 行で知らせ、構文木の照合だけで判定します。`PYWEB_CHECK_NO_TOOLS=1` で、道具を止められます。

出力は `FAIL <ファイル>:<行> [<決まり>] <直し方>` と、同じ形の `WARN` の行と、`INFO` の行で、最後に `RESULT: PASS|FAIL pyweb-check (FAIL n、WARN m、見た行 k、ファイル f、範囲 r)` の 1 行を出して終わります。

## 8. ほかの決まりとの境

同じ誤りを 2 つの検査が持たないよう、受け持ちを分けました。

| 物 | 受け持ち | pyweb-check との関係 |
|---|---|---|
| 型ヒント、Any、type ignore、timeout、shell と eval | `skills/python/references/py-rules.md` の py-check | 見ない。経路の引数の Any だけは、入力の形の決まりとして [入力] で見る |
| 契約の CORS（`x-cors`）と応答の形 | `contract-and-errors.md` の contract-check | 契約は JSON を、pyweb-check は実装を見る。両方を合わせる |
| 文字列で組み立てた SQL | `schema-and-sql.md` の sql-check の [束縛] | sql-check は言語を問わず 1 行ずつ見る。pyweb-check は Django の呼び出しを構文木で見て、前の行で変数に作った SQL も追う |
| 秘密の置き場と入れ替え | infra のスキル | pyweb-check はコードの直書きだけを見る |

Python のコードを書くときは、先に `skills/python/SKILL.md` を開き、`bash skills/python/scripts/py-check.sh` も回します。pyweb-check は、py-check の上に Web の決まりを足す検査です。

## 9. 確かめた物と、確かめていない物

次の物は、2026-12-06 に公開の文書で確かめました。

- ruff の規則の番号と名前。ASYNC210・ASYNC212・ASYNC221・ASYNC251・FAST001・FAST002 を確かめました。
- 同じく ruff の DJ の規則、S105・S106・S608 の番号と名前。
- FastAPI の CORS の文書の、`*` と `allow_credentials=True` を組めないという記述。
- FastAPI の debug と openapi_url の引数の意味。
- FastAPI の Settings の文書の、pydantic-settings と `@lru_cache` の使い方。
- Django の Deployment checklist の SECRET_KEY・DEBUG・ALLOWED_HOSTS の節。
- 同じ一覧のクッキーの節。参照した版は 6.1 です。
- Django の raw SQL の文書の、値は params で渡せという記述。
- Django の extra() の文書の、最後の手段とする記述。

次の物は、確かめていません。

| 確かめていない物 | 理由 | 確かめ方 |
|---|---|---|
| ASYNC210 が requests の呼び出しも拾うか | 規則の文書の例は urlopen だけだった | ruff を入れて、負例 `../evals/fixtures/python-web/bad/app/main.py` で回す |
| SecretStr がログと repr で値を隠すこと | pydantic-settings の文書は使い方だけで、振る舞いの説明を読んでいない | Pydantic の型の文書の SecretStr の節を読む |
| csrf_exempt の危険の説明 | CSRF の使い方の文書に警告が無く、参照の文書を開いていない | Django の CSRF の参照の文書を読む |
| ruff の `--isolated` と `--select` の組で、指摘の形が concise のままか | 手元に ruff が無い | ruff を入れて、完成例で回す |

道具の出力の読み方も、本物の ruff では確かめていません。自己試験は、決まった出力を返す代わりのスクリプトで確かめます。

## 出典

公開の文書から引きました。参照日はどれも 2026-12-06 です。

- FastAPI の文書「CORS (Cross-Origin Resource Sharing)」。https://fastapi.tiangolo.com/tutorial/cors/
- FastAPI の文書「Response Model - Return Type」。https://fastapi.tiangolo.com/tutorial/response-model/
- FastAPI の文書「Settings and Environment Variables」。https://fastapi.tiangolo.com/advanced/settings/
- FastAPI の文書「Concurrency and async / await」。https://fastapi.tiangolo.com/async/
- FastAPI の参照の文書「FastAPI class」。https://fastapi.tiangolo.com/reference/fastapi/
- Pydantic の文書「Models」。https://pydantic.dev/docs/validation/latest/concepts/models/
- pydantic-settings の文書「Settings Management」。https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/
- Django の文書「Deployment checklist」。https://docs.djangoproject.com/en/stable/howto/deployment/checklist/
- Django の文書「Performing raw SQL queries」。https://docs.djangoproject.com/en/stable/topics/db/sql/
- Django の文書「QuerySet API reference」の extra()。https://docs.djangoproject.com/en/stable/ref/models/querysets/
- Django の文書「How to use Django's CSRF protection」。https://docs.djangoproject.com/en/stable/howto/csrf/
- ruff の規則の文書。https://docs.astral.sh/ruff/rules/
