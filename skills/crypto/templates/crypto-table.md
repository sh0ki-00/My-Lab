## 暗号の表

<この設計で暗号を使う所を、守る物ごとに 1 行ずつ書く。方式は skills/crypto/references/choosing-algorithms.md の表から選ぶ>

| 守る物 | 方式 | 鍵の置き場 | 入れ替え | 漏れたときの作り直し |
|---|---|---|---|---|
| <守るデータか通信の名前。例: 注文の配送先の住所の列> | <方式と使うライブラリ。例: AES-256-GCM、cryptography の AESGCM> | <鍵の置き場。例: データ鍵を KMS の鍵で包み、包んだ物だけを行に持つ> | <入れ替えの周期と手順。例: KMS の鍵は 365 日ごとに自動で入れ替える> | <漏れたときに作り直す物と順番。例: 鍵を止め、新しい鍵で全行を包み直す> |

<鍵をコードと設定のファイルに書かないことと、パスワードの保存は skills/security/references/auth-and-session.md に従うことを、1 文ずつ書く>

検査: `bash skills/crypto/scripts/crypto-check.sh --table <この設計書>`
