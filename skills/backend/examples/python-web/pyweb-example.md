# 完成例: 注文の API を FastAPI で書き、Django の設定と並べる

> **3 行でわかる要約**
> 1. 10 の決まりを守って書いた、注文の API の完成例です。主は FastAPI で、Django の設定とビューを 1 組ずつ並べました。
> 2. 入力と応答は Pydantic のモデルにし、設定と秘密は環境変数から読みます。外の API は await で呼び、SQL の値は params で渡します。
> 3. この置き場は pyweb-check と py-check の `--all` で FAIL 0 です。依存は入れていないので、動かしてはいません。

## 1. ファイルと決まりの対応

完成例は、pyproject.toml と 6 つの Python のファイルです。どのファイルが、どの決まりの見本かを表にしました。決まりの番号は `../../references/python-web.md` の 2 節と同じです。

| ファイル | 中身 | 見本の決まり |
|---|---|---|
| `pyproject.toml` | python のスキルの推す設定に、依存と ruff の ASYNC・FAST・DJ を足した物 | 7 |
| `app/settings.py` | 環境変数から読む Settings。秘密の欄は SecretStr で、既定値を置かない | 6、7 |
| `app/schemas.py` | 入力と応答のモデル。入力は知らない欄を断る | 1、2 |
| `app/orders.py` | 経路の関数。同期の書き込みは def、外の API は async def と httpx | 1、2、4 |
| `app/main.py` | アプリを作る関数。CORS は設定から読んだ origin を並べる | 3、5 |
| `django_site/settings.py` | Django の設定。秘密とホストと DEBUG を環境変数から読む | 3、6、8 |
| `django_site/views.py` | 利用者の注文の合計を、params つきの SQL で数える | 9、10 |

注文番号・単価・上限の数は、どれも架空です。決まり 9 は、csrf_exempt を使わないことが見本です。破った書き方は、負例の置き場 `../../evals/fixtures/python-web/bad/` にあります。

## 2. 直す前と直したあと

直す前のコードは、生の辞書を受け取り、そのまま辞書で返していました。さらに async def の中で requests を呼び、CORS では `*` と資格情報を組んでいました。

```python
# 直す前: 入力も応答も形が無く、イベントループを止め、どの origin にも資格情報つきで答えようとする
app = FastAPI(debug=True)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)

@app.post("/orders")
async def create_order(request: Request):
    body = await request.json()
    rate = requests.get(RATE_URL).json()
    return {"order": body, "rate": rate, "cost_yen": COST_YEN}
```

直したあとの経路は `app/orders.py` にあります。入力は OrderCreate で受け、`extra="forbid"` で知らない欄を 422 で断ります。返り値の型は OrderOut なので、原価の欄を足し忘れても、応答には出ません。直す前のコードは、pyweb-check の 5 つの決まりで落ちます。[debug]・[CORS]・[入力]・[応答]・[非同期] です。

## 3. 検査の結果

完成例の置き場を全体で見た出力は、次のとおりです。回したのは 2026-12-06 で、この作業ツリーには ruff も pyright もありませんでした。

```text
$ bash skills/backend/scripts/pyweb-check.sh --all skills/backend/examples/python-web
INFO [道具] ruff が入っていない。回さずに、構文木の照合だけで判定する（入れるのは承認のあと）
RESULT: PASS pyweb-check (FAIL 0、WARN 0、見た行 181、ファイル 6、範囲 全体)
$ bash skills/python/scripts/py-check.sh --all skills/backend/examples/python-web
INFO [道具] pyright・ruff が入っていない。回さずに、構文木の照合だけで判定する（入れるのは承認のあと）
WARN pyproject.toml [設定] 依存があるのにロックファイルが無い。uv.lock などを同じ場所に置いて、版を固定する
RESULT: PASS py-check (FAIL 0、WARN 1、見た行 181、ファイル 6、範囲 全体)
```

py-check の WARN は、ロックファイルが無いことです。ロックファイルは、依存を入れ、版を解いたときにだけ作れます。この完成例は依存を入れない約束なので、作り物のロックファイルは置きませんでした。本物のプロジェクトでは、uv lock で作った uv.lock を同じ場所に置きます。

型の誤りが無いことは、pyright を回すまで確かめられていません。FastAPI と Django も入れていないので、アプリを起動してはいません。確かめたのは、6 つのファイルが構文木として読めて、2 つの検査を通ることだけです。
