# RTK

Bash のコマンドは、フックが自動で `rtk` 経由（例: `git status` → `rtk git status`）に書き換え、出力を圧縮する。自分で `rtk` を付けなくてよい。

- 圧縮で必要な行が欠けたら、`rtk proxy <コマンド>` で元の出力を見る。
- `[+N hidden: rtk recall <ID>]` と出たら、`rtk recall <ID>` で省略された分を見る。
