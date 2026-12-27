# profile-photo-gen

profile-photo-gen は、本人の写真で自然なプロフィール写真を作れるかを試すための道具です。

> **3 行でわかる要約**
> 1. 自前の技術「癖ぬき学習」を、小さな費用で試すために作っています。
> 2. いまは準備の段階（段階 0）で、写真の検査と、学習・生成の最小のプログラムだけがあります。
> 3. 顔写真を外へ送る機能は無く、写真を仕上げる機能もまだありません。

癖ぬき学習では、モデルが描くときの癖を実写との差から取り出し、癖から離れる向きに鍛えます。

## 動かし方

[uv](https://docs.astral.sh/uv/)（Python の道具）が入っていれば、このフォルダで次の命令が動きます。

```sh
uv sync
uv run pytest
uv run profile-photo prepare
```

- 期待結果: 最後に「用意できました」と、写真の置き場が出ます。学習と生成の試験も回すときは、`uv sync --extra gpu` を先に打ちます。数 GB の部品が入ります。

## 命令

写真は `~/ProfilePhotoData/photos` の中の、用途の名前のフォルダに入れます。フォルダは `prepare` が作ります。

| 命令 | すること |
|---|---|
| `uv run profile-photo prepare` | 置き場を作り、顔の検査の部品を取り寄せる |
| `uv run profile-photo consent --name 名前` | E フォルダの 3 枚で、本人の同意を記録する |
| `uv run profile-photo inspect` | 写真ごとの合否と、足りない写真を出す。書き添えの表 `memo.csv` も作る |
| `uv run profile-photo withdraw` | 同意を取り消し、顔の特徴量を消す。同意を記録し直すときも、先に打つ |
| `uv run profile-photo measure-prepare --user 利用者名` | 人の写らない写真で、GPU の実測の荷物を作る |
| `uv run profile-photo measure-open フォルダ` | 実測の結果を開く |

## 守ること

守っていただくことは 2 つで、写真を外に漏らさないことと、鍵を失くさないことです。

- 写真・鍵・同意の記録を、このリポジトリに置かないでください。リポジトリは公開です。置き場が git の中かクラウド同期のフォルダなら、道具が止まります。
- `~/ProfilePhotoData/keys` の鍵を失くすと、GPU の業者から戻した結果を開けなくなります。

## 置き場の地図

手元で動く部分と、GPU で動く部分を分けています。

| 置き場 | 中身 |
|---|---|
| `src/profile_photo/` | 手元で動く部分。写真の検査、同意、不足の一覧、暗号、命令 |
| `src/profile_photo/gpu/` | GPU で動く部分。学習、生成、実測 |
| `src/profile_photo/scene_sets/` | 比べるときに使う場面。評価用の 10 場面と、調整用の 5 場面 |
| `tests/` | 試験。本物の顔写真は使わない |

## 困ったとき

止まったときは「止まりました」の後に理由が出ます。取り寄せで止まるときは、通信を確かめて同じ命令をもう 1 度打ってください。

## 借りている部品

商用を許す部品だけを使っています。

| 部品 | ライセンス |
|---|---|
| Z-Image（土台のモデル） | Apache 2.0 |
| YuNet（顔の検出） | MIT |
| SFace（顔の特徴量） | Apache 2.0 |
| Poly Haven の写真（実測の材料） | CC0 |
