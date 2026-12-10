#!/bin/sh
#
# $USER の Codex 開発用設定・共通指示 (RTK / INPUT.md / WORKFLOW.md)・agent-skills を配置する。
# codex / rtk 本体は install-codex.sh / install-rtk.sh で入れておくこと。
#
set -e

ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT_DIR/lib/common.sh"

require_cmd getent
[ -n "${USER:-}" ] || die 'USER が未設定。設定先のユーザーを指定する。'
USER_HOME=$(getent passwd "$USER" | cut -d: -f6)
case "$USER_HOME" in
    /*) ;;
    *) die "$USER のホームディレクトリを取得できなかった。" ;;
esac

CODEX_DIR=${CODEX_HOME:-$USER_HOME/.codex}
case "$CODEX_DIR" in
    /*) ;;
    *) die 'CODEX_HOME は絶対パスで指定する。' ;;
esac

# 全ステップ実行中は .bashrc の PATH がまだ反映されていないことがある。
PATH="$USER_HOME/.local/bin:$PATH"
export PATH
require_cmd rtk

# Ubuntu のシステム Python を使い、pyenv 等で入れた Python との混在を避ける。
if ! /usr/bin/python3 -c 'import tomlkit' >/dev/null 2>&1; then
    apt_install python3 python3-tomlkit
fi

/usr/bin/python3 "$ROOT_DIR/lib/codex-config.py" "$CODEX_DIR" "$USER_HOME"

# Claude と共通の skill を Codex のユーザースキル置き場に入れる。
# 利用者が自分で置いた skill は残し、リポジトリにある名前のものだけ入れ替える。
SKILLS_DIR="$USER_HOME/.agents/skills"
mkdir -p "$SKILLS_DIR"
# リポジトリから外した skill は名前を挙げて消す。
for _name in git-workflow frontend-patterns security-review e2e-testing github-ops \
    postgres-patterns; do
    rm -rf "${SKILLS_DIR:?}/$_name"
done
for _skill in "$ROOT_DIR"/agent-skills/*/; do
    _name=$(basename "$_skill")
    rm -rf "${SKILLS_DIR:?}/$_name"
    cp -rf "$_skill" "$SKILLS_DIR/$_name"
done

# フックの登録 (hooks.json) と Codex 用の RTK.md の生成は rtk に任せる。Claude 用フックには触れない。
# RTK のグローバル初期化にも同じユーザーと CODEX_HOME を渡す。
HOME="$USER_HOME" CODEX_HOME="$CODEX_DIR" rtk init --codex --global

# 共通指示は AGENTS.md 1 つにまとめる。INPUT.md と WORKFLOW.md は Claude と共通。
# RTK の説明は rtk が書いたものから、管理用のコメント行と先頭の空行を除いて使う。
RTK_BODY=$(mktemp)
sed -e '/^<!-- rtk-owned/d' "$CODEX_DIR/RTK.md" | sed -e '/./,$!d' > "$RTK_BODY"
set -- "$RTK_BODY" "$ROOT_DIR/config/INPUT.md" "$ROOT_DIR/config/WORKFLOW.md"
write_instructions "$CODEX_DIR/AGENTS.md" "$@"

# override があると AGENTS.md は読まれないため、そちらにも同じ指示を入れる。
OVERRIDE="$CODEX_DIR/AGENTS.override.md"
if [ -s "$OVERRIDE" ]; then
    [ -e "$OVERRIDE.bak" ] || cp -p "$OVERRIDE" "$OVERRIDE.bak"
    write_instructions "$OVERRIDE" "$@"
fi
# INPUT.md は以前、別ファイルで配って @ で参照していた。
rm -f "$RTK_BODY" "$CODEX_DIR/INPUT.md"

log "$CODEX_DIR に Codex の開発用設定を配置した。"
note "Codex の設定と共通指示は次回の Codex 起動から有効。'rtk gain' で削減量を見られる。"
