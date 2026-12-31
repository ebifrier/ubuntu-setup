# ubuntu-setup
The setup file for ubuntu.

## 使い方

```sh
./setup.sh                # 全部 (wsl -> locale -> packages -> dotfiles -> git -> gh -> awscli -> docker -> nvidia -> pnpm -> claude -> rtk -> codex -> orca-server -> codex-config -> claude-config -> antigravity-config)
./setup.sh docker         # 特定のステップだけ
./setup.sh docker pnpm    # 複数指定も可 (指定した順に実行)
./setup.sh -h             # ステップ一覧
```

ステップの定義は `setup.sh` 冒頭の `STEPS` 1箇所にまとまっている
(名前 / スクリプト / 説明)。ステップを足すときはここに1行足して
`install/install-<名前>.sh` を置く。`all` の実行順もこの並び。

「次のログインから有効」のような注意書きは各スクリプトが `note` で登録し、
`setup.sh` の最後に「セットアップ後のメモ」としてまとめて出る。

### install-wsl.sh

WSL2 の Ubuntu 向けの設定。`/etc/wsl.conf` で Windows 側のドライブと `PATH` を
持ち込まないようにし、それでも必要になる VS Code の拡張ディレクトリだけを
`/etc/fstab` で read-only マウントして通す。

```sh
install/install-wsl.sh              # Windows ユーザー名は自動で拾う
install/install-wsl.sh igoshogi     # 拾えないときは手で渡す
```

WSL でなければ何もせずに終わるので、`all` に入れっぱなしで害はない。
Windows ユーザー名は 引数 → 環境変数 `WIN_USER` → `cmd.exe /c echo %USERNAME%`
→ `/mnt/c/Users` の走査 の順で決める (interop を切ったあとは `cmd.exe` が
使えないので、後ろ2つで拾う)。

`/etc/wsl.conf` に書くのは次の4つ。

```ini
[automount]
enabled = false
mountFsTab = true

[interop]
enabled = false
appendWindowsPath = false
```

- `automount.enabled = false` — `/mnt/c` などの自動マウントをやめる。DrvFs 越しの
  ファイルアクセスは遅くパーミッションも Linux のものではないので、作業ファイルは
  Linux 側の ext4 に置く
- `automount.mountFsTab = true` — 自動マウントは切っても `/etc/fstab` は読ませる。
  下の VS Code 用のマウントはこれで効く
- `interop.enabled = false` — Linux から Windows の `.exe` を起動する仕組みを切る
- `interop.appendWindowsPath = false` — `PATH` に Windows 側のパスを継ぎ足さない。
  `python` や `node` が Windows 側のものに解決される事故が無くなり、パス探索も速くなる

ファイルは丸ごと上書きせずこの4キーだけを差し替えるので、Ubuntu 既定の
`[boot] systemd=true` のような他の設定は残る。`wsl.conf` / `fstab` とも、
書き換える前の中身は初回だけ `.bak` に退避する。

**VS Code の「Connect to WSL」**: WSL 拡張はサーバー起動スクリプト
(`wslServer.sh`) を Windows 側の拡張ディレクトリから読むので、automount を
無効にしたままでは接続できない。そのディレクトリだけを `/etc/fstab` に書いて通す。

```
# >>> ubuntu-setup: vscode-extensions >>>
C:\Users\<Windowsユーザー>\.vscode\extensions /mnt/c/Users/<Windowsユーザー>/.vscode/extensions drvfs ro,uid=1000,gid=1000 0 0
# <<< ubuntu-setup: vscode-extensions <<<
```

- バージョン付きの `ms-vscode-remote.remote-wsl-<ver>` ではなく親の `extensions` を
  指すので、拡張が更新されても修正は要らない
- `uid` / `gid` は実行ユーザーのもの (`id -u` / `id -g`)、ユーザー名に空白があれば
  fstab の区切りと衝突しないよう `\040` に逃がす
- マーカー行で囲んだブロックなので、何度流しても重複せず、ユーザー名を変えて
  流し直せばその行だけ差し替わる

マウント先のディレクトリもスクリプトが作る。automount がまだ生きている間は
`/mnt/c` に drvfs が被っていて、その下に `mkdir` しても Windows 側に作られるだけで
マウント先にはならないので、再帰しない bind mount で下地の `/mnt` を覗いて作る。

反映は PowerShell で `wsl --shutdown` してから入り直したときから
(「セットアップ後のメモ」にも出る)。接続は Windows 側の VS Code から張る
— interop を切っているので、WSL の中から `code .` で開く使い方はできない。

### install-locale.sh

`ja_JP.UTF-8` を生成して `LANG` の既定にする
(`locale-gen` が無ければ `locales` パッケージを入れてから実行する)。

```sh
install/install-locale.sh                # ja_JP.UTF-8
install/install-locale.sh en_US.UTF-8    # ロケール指定
```

反映は次のログインから。今のシェルで使うなら `export LANG=ja_JP.UTF-8`。

### install-packages.sh

apt で以下を入れる。

- 基本: `tmux` `git` `curl` `wget` `build-essential` `ca-certificates`
- 開発ツール: `global` (gtags) `python3-pip` `unzip` `htop` `jq` (`jq` は statusline のスクリプトが使う)

### install-dotfiles.sh

`config/` 直下の隠しファイル (`.tmux.conf`) を `$HOME` にそのまま配置する。

`config/` のドットで始まるものは全部配るので、dotfile を足したいときは
`config/` に置くだけでよい (スクリプトの修正は要らない)。
通常ファイルは対象外で、必要ならそれぞれのスクリプトが配る。

上書きコピーなので `$HOME` の他のファイルは残る。

### install-git.sh

`git config --global` で `user.name` / `user.email` を設定する。

```sh
install/install-git.sh                            # ebifrier <ebifrier@gmail.com>
install/install-git.sh someone foo@example.com    # 名前とメールを指定
```

環境変数 `GIT_USER_NAME` / `GIT_USER_EMAIL` でも上書きできる。
別人の環境に配るときはここを変える。

あわせて `init.templateDir` を `~/.config/git/template` (中身は `config/git-template/`)
に向け、Claude の `Co-Authored-By: ... <noreply@anthropic.com>` と
`Generated with [Claude Code]` の行を消す `commit-msg` フックを配る。
`settings.json` の `attribution` を空にしていても、モデルが自分で書くことがあるため。

`core.hooksPath` と違って各リポジトリの `.git/hooks` (husky など) は生きたままだが、
入るのは新しく clone / init したリポジトリだけ。既存のリポジトリはその中で
`git init` を打つと (既存ファイルを壊さずに) フックがコピーされる。

### install-gh.sh

GitHub CLI (`gh`) を公式 apt リポジトリ (cli.github.com) から入れる。
Ubuntu 同梱の `gh` は版が古いので使わない。

```sh
install/install-gh.sh
```

認証はしないので、使う前に `gh auth login` を手で通す
(未認証なら「セットアップ後のメモ」に出る)。

### install-awscli.sh

AWS CLI v2 を公式の zip インストーラ (awscli.amazonaws.com) から入れる。
Ubuntu 同梱の `awscli` は v1 で版も古いので使わない。

```sh
install/install-awscli.sh           # 最新版
install/install-awscli.sh 2.27.54   # バージョン指定
```

`/usr/local/aws-cli` に入り、`/usr/local/bin/aws` から辿れる。
既に入っていれば `--update` で入れ直す。

認証情報は設定しないので、使う前に `aws configure` を手で通す
(`~/.aws` が無ければ「セットアップ後のメモ」に出る)。

### install-docker.sh

Docker Engine を公式 apt リポジトリ (download.docker.com) から入れる。
`docker compose` (plugin) と buildx も一緒に入る。
Ubuntu 同梱の `docker.io` / `docker-compose` / `podman-docker` は競合するので先に外す。

```sh
install/install-docker.sh
```

実行ユーザーを `docker` グループに入れるので、再ログイン後は `sudo` 無しで使える
(すぐ試すなら `newgrp docker`)。

### install-nvidia.sh

GPU を渡した LXC コンテナの中に、NVIDIA ドライバの **userspace だけ**を入れる。

```sh
install/install-nvidia.sh              # ホストのドライバ版に自動で合わせる
install/install-nvidia.sh 580.82.07    # バージョン指定
```

コンテナはホストとカーネルを共有するので、カーネルモジュールはホスト側のものを
そのまま使う。ここで入れるのは `libcuda` / `nvidia-smi` などの userspace だけで、
インストーラは `--no-kernel-modules` で走らせる。

**ホストのモジュールとコンテナの userspace は版が完全に一致していないと動かない**
(`Failed to initialize NVML: Driver/library version mismatch`)。
版はスクリプトに焼かず、次の順で決める。

1. 引数
2. 環境変数 `NVIDIA_DRIVER_VERSION`
3. `/proc/driver/nvidia/version` (ホストのモジュールがコンテナからも見える)

これで 4060 Ti のマシンと 5090 のマシンで同じスクリプトがそのまま通る。

`/dev/nvidia0` がキャラクタデバイスとして見えなければ何もせずに終わるので、
VM や GPU 無しのマシンでも `all` に入れっぱなしで害はない。
(ホストにデバイスが無いまま LXC が起動すると、`/dev/nvidia0` が空の通常ファイルとして
作られることがあるので、存在だけでは判定しない。)

`docker` が入っていれば続けて `nvidia-container-toolkit` も入れて
`docker run --gpus all` を使えるようにする。このとき unprivileged な LXC では
`no-cgroups = true` を設定する (コンテナ内からホストの cgroup を触れないため。
これを外すと `nvidia-container-cli` が `operation not permitted` で落ちる)。

CUDA toolkit や PyTorch はプロジェクトごとに入れる前提で、ここでは扱わない。

**ホストのドライバを更新したら、コンテナ側も `./setup.sh nvidia` を流し直すこと。**

### install-pnpm.sh

[pnpm](https://pnpm.io/) を `~/.local/share/pnpm` (`PNPM_HOME`) に入れて、Node.js も
pnpm に管理させる (`pnpm runtime`)。以前の mise / nvm の置き換え。

```sh
install/install-pnpm.sh        # pnpm + Node.js (LTS)
install/install-pnpm.sh none   # pnpm 本体だけ (Node.js は入れない)
```

pnpm 本体は公式のスタンドアロン版 (Node.js 不要) で、グローバルの Node.js は
`pnpm runtime set node lts -g` で入れる。流し直すとどちらも最新に上がる。

プロジェクトごとのバージョン固定は `package.json` に書く。

- pnpm — `packageManager` (`"pnpm@12.16.1"` など)。別のバージョンで叩いても pnpm が自動で切り替える
- Node.js — `devEngines.runtime` (`{"name": "node", "version": "22.x", "onFail": "download"}`)。
  `pnpm install` が取ってきてロックファイルに記録する

`npm` / `npx` は入らない。`npx` の代わりに `pnpm dlx` (`pnpx`) を使う
(context7 MCP もこれで起動している)。

`.bashrc` には `$PNPM_HOME/bin` への PATH を通す (公式インストーラには書かせない)。
`node` もここに入るので、`ssh <host> <cmd>` や cron のような非対話シェルからも
`node` / `pnpm` が使える。

mise / nvm から乗り換えた場合、このリポジトリが `.bashrc` に書いたブロックは自動で消える。
mise 本体と入れたツールは `mise implode --config`、nvm は `~/.nvm` と nvm 公式インストーラが
`.bashrc` に書いた `NVM_DIR` の行を自前で消す。

### install-claude.sh

Claude Code を公式のネイティブインストーラで入れる。
バイナリは `~/.local/share/claude/` に置かれ、`~/.local/bin/claude` から起動する
(`~/.local/bin` への PATH を `.bashrc` に追記する)。ネイティブ版は自動更新される。

```sh
install/install-claude.sh           # latest チャンネル
install/install-claude.sh stable    # stable チャンネル (約1週間遅れ)
install/install-claude.sh 2.1.89    # バージョン指定
```

初回はログインが必要なので `claude` を起動してブラウザの指示に従う。

### install-rtk.sh

[rtk](https://github.com/rtk-ai/rtk) (Rust Token Killer) を公式インストーラで
`~/.local/bin/rtk` に入れる。`git status` のような bash コマンドの出力を
圧縮して Claude Code / Codex に渡し、トークン消費を減らすプロキシ。

```sh
install/install-rtk.sh          # 最新版
install/install-rtk.sh v0.28.2  # バージョン指定
```

Claude Code からは `settings.json` の `PreToolUse` フック (`rtk hook claude`)
が `git status` -> `rtk git status` のように書き換える。フックは rtk 本体の
サブコマンドで、登録は `install-claude-config.sh` が配置する `settings.json`
に入っているので、rtk 単体で入れただけでは有効にならない。

Codex では `install-codex-config.sh` が `rtk init --codex --global` を実行して、
同じ働きの `PreToolUse` フック (`rtk hook codex`) を `hooks.json` に登録する。

削減量は `rtk gain` で見られる。

### install-codex.sh

[Codex CLI](https://github.com/openai/codex) (OpenAI) を公式インストーラで
`~/.local/bin/codex` に入れる。本体は `~/.codex/packages/standalone/` に置かれ、
`~/.local/bin/codex` はそこへのリンク。

```sh
install/install-codex.sh            # 最新版
install/install-codex.sh 0.150.1    # バージョン指定
```

インストーラは `~/.local/bin` が `PATH` に無いと `.bashrc` に自前のブロックを
足すので、先に `ensure_local_bin` で通してから走らせている
(`.bashrc` の PATH はこのリポジトリの `local-bin` ブロックに一本化する)。

Linux 版のサンドボックスは bubblewrap を使うので、`bubblewrap` を apt で入れ、
`/etc/apparmor.d/bwrap-userns-restrict` を `apparmor_parser -r` で読み込み直す。
Ubuntu 24.04 以降は AppArmor が非特権の user namespace を制限しており、
このプロファイルが効いていないと bwrap が失敗する。プロファイルか
`apparmor_parser` が無い環境 (WSL や LXC など) ではこの手順は飛ばす。

初回はログインが必要なので `codex` を起動してブラウザの指示に従う。

### install-orca-server.sh

[Orca](https://orca.dev) のサーバー単体版を公式の GitHub Releases から入れる。
手元の Orca (デスクトップ / モバイル) から繋ぐと、ターミナルやエージェントが
このマシンで動く。デスクトップ版の `.deb` と違い、GTK や X11 は要らない。

```sh
install/install-orca-server.sh             # 最新版
install/install-orca-server.sh 1.4.324     # バージョン指定
install/install-orca-server.sh --service   # 入れて常駐させる
```

`/opt/orca-server` に入り、`/usr/local/bin/orca-ide` から辿れる
(Linux でのコマンド名は `orca` ではなく `orca-ide`)。取得したファイルは
同じリリースのチェックサムと照合する。流し直すと最新に上がり、常駐中なら
サービスを止めて差し替えてから起動し直す。

**常駐は `--service` を付けたときだけ。** サーバーは既定で全インターフェースの
ポート 6768 で待ち受けるので、`all` では本体を入れるだけにしている。
`--service` は linger を有効にして、systemd のユーザーサービス
`orca-serve.service` を登録する。後ろに書いた引数は
`orca-ide serve service install` にそのまま渡る。

```sh
install/install-orca-server.sh --service --bind 100.64.1.20   # Tailscale だけで待ち受ける
orca-ide serve service status                                 # 状態
orca-ide serve service uninstall                              # 常駐をやめる
```

登録は毎回作り直すので、`--service` を流し直すときは同じ引数を付ける。
サービスの `PATH` には `~/.local/bin` と pnpm の `bin` を入れてあり、
`claude` / `codex` / `node` はそこから見つかる。

手元の Orca とは、サーバー側で出したリンクを **Settings → Remote Orca Servers →
Add server** に貼って繋ぐ。リンクはパスワードと同じ扱いにする。

```sh
orca-ide pair --address <サーバーの IP>
```

Orca のリモートサーバー機能はベータ版で、ポートをインターネットに直接公開しない。
Tailscale や LAN の中で使う。

### install-codex-config.sh

`$USER` のアカウント情報 (`getent passwd "$USER"`) からホームディレクトリを
取得して、`<ホーム>/.codex/config.toml` を生成・更新する。
ユーザー名や `/home` は固定しない。`CODEX_HOME` が設定されている場合は
その絶対パスを設定先に使う。通常の開発ユーザーで実行する。

```sh
./setup.sh codex-config
# 本体から入れる場合
./setup.sh rtk codex codex-config
```

設定内容は次のとおり。

- `sandbox_mode = "workspace-write"`: 作業ディレクトリ内の書き込みを許可
- `approval_policy = "on-request"`: サンドボックス外の操作を承認の対象にする
- `approvals_reviewer = "auto_review"`: 対象の承認を自動レビューに回し、手動確認を減らす (Approve for me)
- `sandbox_workspace_write.network_access = true`: 外部ネットワークへの接続を許可
- `sandbox_workspace_write.writable_roots`: 対象ユーザーの `.local` と `.cache` を追加
- `mcp_servers.context7`: context7 MCP を `pnpm dlx @upstash/context7-mcp` で起動する
  (`env` など自分で足したキーは残す)

既存のモデル・MCP・プラグイン設定やコメントは保持し、上記の管理対象キーだけを
更新する。既存の `writable_roots` も残し、追加パスは重複させない。
変更前の設定は初回だけ `config.toml.bak` に退避する。
TOML の処理には apt の `python3-tomlkit` を使い、無い場合は自動で入れる。
不正な TOML は書き換えずに停止する。

RTK 本体は先に `install-rtk.sh` で入れておく。
`rtk init --codex --global` で同じ設定先にフックと `RTK.md` を配置する。

共通指示は `AGENTS.md` 1 つにまとめる (仕組みは「エージェントの共通指示」)。
空でない `AGENTS.override.md` がある場合は、初回の内容を `.bak` に残して
そちらにも同じ指示を書き込む。反映は次回の Codex 起動から。

`agent-skills/` の skill を `<ホーム>/.agents/skills` (Codex のユーザースキル置き場) に
コピーする。自分で置いた skill は残し、リポジトリにある名前のものだけ入れ替える。
リポジトリから外した skill (git-workflow / frontend-patterns / security-review /
e2e-testing / github-ops / postgres-patterns) と、改名前の codex-review は残っていれば消す。
管理ポリシーで制限されている権限はこの設定では拡張できない。
自動レビューは対応する Codex で利用できる。sudo のパスワード認証は別途必要なので、
依存パッケージの導入時は通常のターミナルで実行する。

### install-claude-config.sh

`.claude/` 以下 (settings.json / scripts) と `agent-skills/` を
`$HOME/.claude` に配置し、共通指示を `CLAUDE.md` 1 つにまとめる
(仕組みは「エージェントの共通指示」)。セッション履歴・キャッシュ・認証情報は含めていない。
skill はリポジトリにある名前のものだけ入れ替え、リポジトリから外したものは消す。
`skills/synced` (claude.ai のアカウントから同期されるスキル) や Orca が置いた skill、
自分で置いた skill は残す。
以前配っていた `rules/context7.md` は context7 MCP の instructions と
`context7-mcp` skill に中身が被るので廃止した。残っていれば消す。
`settings.json` は既存のものにリポジトリ側を重ねてマージする
(キーが被ればリポジトリ側が勝ち、配列は丸ごと置き換わる)。
`hooks` だけはリポジトリが配るコマンドのみを入れ替え、Orca などが登録したフックは残す。

`settings.json` には rtk の `PreToolUse` フック (`rtk hook claude`) の登録も
入っているので、rtk 本体は `install-rtk.sh` で入れておく。

もう一つの `PreToolUse` フック (`scripts/no-coauthor.sh`) は、`Co-Authored-By:` を
含む `git commit` を止めて Claude に付け直させる (`git commit -F` でファイルから
渡されたものは見えないので、`install-git.sh` の `commit-msg` フックと併用する)。

```sh
install/install-claude-config.sh
```

プラグインは入れない。context7 MCP は `claude mcp add --scope user` で登録する (登録済みなら何もしない)。
context7 の API キーが要るときは `settings.json` の `env` に足す
(キー自体はリポジトリに置かないこと)。

以前入れていたプラグイン (joseki / superpowers / typescript-lsp / frontend-design /
feature-dev / commit-commands) は廃止した。joseki の skill の一部は `agent-skills/` に移してある。
このスクリプトはこれらが残っていればアンインストールし、
`settings.json` の `enabledPlugins` からも消す。joseki のマーケットプレイスと、
claude-plugins-official のプラグインを自分で有効にしていなければ
`extraKnownMarketplaces` の claude-plugins-official の登録も消す。

### install-antigravity-config.sh

`./setup.sh antigravity-config` で `~/.gemini/GEMINI.md` に共通指示だけを配置する。
Antigravity 本体のインストールや RTK フックの登録は行わない。

### エージェントの共通指示

`lib/common.sh` の `write_instructions` が各ファイルに共通指示の本文を埋め込む。

| エージェント | 配布先 | 共通指示の前に入れる RTK の説明 |
| --- | --- | --- |
| Claude Code | `~/.claude/CLAUDE.md` | `config/RTK.md` |
| Codex | `~/.codex/AGENTS.md` | `rtk init` が作る `<CODEX_HOME>/RTK.md` |
| Antigravity | `~/.gemini/GEMINI.md` | なし |

音声入力の補正は [INPUT.md](config/INPUT.md)、全プロジェクトの作業規則は
[WORKFLOW.md](config/WORKFLOW.md)、Orca の運用方針は [ORCA.md](config/ORCA.md) が正本。
3 つとも常に配る。

Orca ではプロジェクトの担当 Bot が相談から結果報告までの窓口になる。
リポジトリ外の Bot ホームでも `orca.yaml` は不要。
新規の実装は独立して確認・合流できる作業ごとにワークスペースを分け、作業内容が分かる名前を付ける。
ワークスペースは Orca の既定どおり担当 Bot の下に表示し、起動後に親設定を外さない。
作業場所は main への合流を確認するまで残し、担当のタブはタスクが完了したら合流を待たずに閉じる。
同じ完了条件への修正・レビュー対応・再検査・合流は、閉じた担当を再開して同じ担当が続ける。
ユーザーが直接依頼した場合もそのタブで続け、Bot は指示を重ねず成果物ごとの Item で進捗を追う。

完了後の別の不具合や試運転後の新規改修、大規模な設計変更は、区切りで新しいチャットに引き継ぐ。
作業場所とブランチが残っていれば再利用し、片付け済みなら最新の main から始める。
Bot は Item の判断・成果・検査結果・未決事項・完了条件を新担当に伝え、
旧担当のタブが残っていれば Orca で閉じる。
ユーザーの直接作業や保持指定を尊重し、他のタブや利用中の環境に影響する場合は残して理由を報告する。

ワークスペースと合流の規則は、担当 Bot のあるプロジェクトでの Orca 上の Git 作業と、
ルートに `orca.yaml` がある Git リポジトリに適用する。
main の通常チャットからの変更依頼は担当 Bot に、担当 Bot がなければ独立したワークスペースに引き継ぐ。
実装担当が報告前に検査し、作業ブランチに目的別にコミットする。
main への合流はその都度、明示された範囲でのみ行う。push と PR 作成も同じだが、
プロジェクトに合流の判断基準があり、差分が PR自動か PR手動に当たるときは、
依頼の完了条件を満たした時点で指示を待たずに PR 作成まで進める。PR自動でもマージは合流の指示を待つ。
途中経過の報告や判断待ち、調査のみの作業、「コミットまで」などの指定があるときは自動では作らない。
合流方法はプロジェクトの基準で直接・PR自動・PR手動を選ぶ。
基準がなければ PR手動にする。作業中の任意レビューとは別に、PR 作成前の AI レビューは必須。

main への合流を確認した後（PR手動も実際の合流後）、または調査だけで完了した後は、
担当 Bot の有無を問わず、安全確認の上で個別の追加依頼なしに専用ワークスペースを Orca から片付ける。
削除前に Bot は Item に、担当 Bot がいない場合は担当エージェントが削除対象外の依頼元の会話などに
成果・検査結果を残してユーザーに報告する。自分の作業タブも閉じる場合は、対象外の Orca セッションに
削除と結果確認を引き継ぐ。報告や引き継ぎを確認できなければ残して理由を報告する。
既存の片付け用フックを実行し、ローカル作業ブランチも削除する。main や共有の作業場所は対象外。
未反映の作業や必要なデータ、保持指定、判断待ちがある場合や、他の作業や利用者への影響を
否定できない場合は、強制削除せず残して理由を報告する。

Claude と Codex に共通の [cross-review](agent-skills/cross-review/SKILL.md) を配る。
レビュー役は Codex で実装したら Claude、Claude で実装したら Codex とし、
`--by claude`、`--by codex`、`--by agy` で明示できる。選んだ CLI のインストールと認証が必要。

正本を編集したら `./setup.sh codex-config claude-config antigravity-config` で再配置する
(Claude と Codex は設定や skill も更新する)。
マーカー内の本文を差し替え、外に書いた利用者の指示は残す。
Claude と Codex は以前の版が足した `@RTK.md`・`@INPUT.md` の参照も取り除く。

### lib/common.sh

各スクリプトから読み込む共通処理。単体では実行しない。

```sh
ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT_DIR/lib/common.sh"
```

- `log` / `warn` / `die` — メッセージ出力。`die` は終了コード 1 で止まる
- `note <文言>` — 「次のログインから有効」のような後で読ませたい注意書きを溜める。
  `setup.sh` の最後 (単体実行ならそのスクリプトの最後) にまとめて出る。同じ文言は1回だけ
- `require_cmd <コマンド>...` — 無ければ `install-packages.sh` を案内して止まる
- `apt_install <パッケージ>...` — `apt-get update` は1プロセスにつき1回だけ走る。
  リポジトリを足した直後など、明示的に更新したいときは `apt_update force`

`.bashrc` への追記は `ensure_bashrc_block <名前>` に集約してある。
中身を標準入力で渡すと、マーカー行で囲んだブロックとして書き込む。

```sh
# >>> ubuntu-setup: local-bin >>>
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) PATH="$HOME/.local/bin:$PATH" ;;
esac
export PATH
# <<< ubuntu-setup: local-bin <<<
```

- 何度流しても重複しない (中身が同じなら何もしないので、ブロックの順序も変わらない)
- 中身を変えて流し直すと、そのブロックだけ差し替わる
- `remove_bashrc_block <名前>` で消せる (pnpm が mise / nvm のブロックを片付けるのに使っている)
- マーカーが無かった頃の `# ubuntu-setup: <名前>` 形式は `remove_legacy_bashrc_block` が移行用に消す

### adduser.sh

ユーザーを作り、`docker` / `sudo` グループに入れる。

```sh
./adduser.sh <user> [uid]
```

`uid` を省略すると `useradd` の自動割り当てに任せる (グループはユーザー名と同じものを作る)。

あわせて以下も設定する。

- `/root/.ssh/authorized_keys` を `~<user>/.ssh/` にコピー (無ければ飛ばす)
- `/etc/sudoers.d/<user>` を置いてパスワード無しの `sudo` を許可

他の環境に単体で持っていけるよう、`lib/common.sh` には依存させていない。

## ディレクトリ構成

```
setup.sh              # 入口。ステップの定義 (STEPS) もここ
install/install-*.sh  # ステップごとの本体
lib/common.sh         # 共通処理 (メッセージ / apt / .bashrc)
config/               # 配置するもの
  .tmux.conf                             # -> $HOME
  RTK.md, INPUT.md, WORKFLOW.md, ORCA.md # エージェントの共通指示
.claude/              # -> ~/.claude (このリポジトリ自身の設定も兼ねる)
agent-skills/         # Claude / Codex 共通の skill -> ~/.claude/skills, ~/.agents/skills
```
