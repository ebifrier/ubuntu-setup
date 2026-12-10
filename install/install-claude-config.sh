#!/bin/sh
#
# .claude 以下の設定・共通指示 (CLAUDE.md)・agent-skills を $HOME/.claude に配置する。
# claude 本体は install-claude.sh で入れておくこと。
#
set -e

ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT_DIR/lib/common.sh"

SRC="$ROOT_DIR/.claude"
DEST="$HOME/.claude"

require_cmd jq

# 全ステップ実行中は .bashrc の PATH がまだ反映されていないことがある。
PATH="$HOME/.local/bin:$PATH"
export PATH
HAS_CLAUDE=
command -v claude >/dev/null 2>&1 && HAS_CLAUDE=1

mkdir -p "$DEST"

# 廃止したプラグイン。joseki の中身の一部は agent-skills/ と .claude/skills/ に移してある。
# superpowers は毎セッション指示を差し込むのと feature-dev と役目が被るので、
# typescript-lsp は typescript-language-server を入れていないので、
# frontend-design は画面を作る作業がほぼ無いので、
# feature-dev / commit-commands は使っておらず組み込みの機能で足りるので外した。
# settings.json をマージする前に、claude 側の登録とキャッシュを外しておく。
RETIRED_PLUGINS="joseki@joseki
superpowers@claude-plugins-official
typescript-lsp@claude-plugins-official
frontend-design@claude-plugins-official
feature-dev@claude-plugins-official
commit-commands@claude-plugins-official"
if [ -n "$HAS_CLAUDE" ]; then
    _installed=$(claude plugin list --json 2>/dev/null) || _installed='[]'
    for _id in $RETIRED_PLUGINS; do
        if printf '%s' "$_installed" |
            jq -e --arg id "$_id" 'any(.[]; .id == $id and .scope == "user")' >/dev/null; then
            claude plugin uninstall "$_id" --scope user
        fi
    done
    if claude plugin marketplace list --json 2>/dev/null |
        jq -e 'any(.[]; .name == "joseki")' >/dev/null; then
        claude plugin marketplace remove joseki
    fi
fi

# 共通指示は CLAUDE.md 1 つにまとめる。INPUT.md と WORKFLOW.md は Codex と共通。
write_instructions "$DEST/CLAUDE.md" \
    "$ROOT_DIR/config/RTK.md" "$ROOT_DIR/config/INPUT.md" "$ROOT_DIR/config/WORKFLOW.md"
# 以前は別ファイルで配って @ で参照していた。
rm -f "$DEST/RTK.md" "$DEST/INPUT.md"

# settings.json は claude 側でも書き足される (autoMode, modelSettings など) ので、
# 既存のものにリポジトリ側を重ねる。キーが被ればリポジトリ側が勝つ。
# 配列は要素ごとではなく丸ごと置き換わる。
# 重ねるだけでは消えないので、廃止したプラグインの登録はここで消す。
# claude-plugins-official のプラグインを自分で有効にしていなければ、
# 以前リポジトリが足していたマーケットプレイスの登録も消す。
if [ -f "$DEST/settings.json" ]; then
    _tmp="$DEST/settings.json.tmp"
    jq -s --arg retired "$RETIRED_PLUGINS" '.[0] * .[1]
        | reduce ($retired | split("\n")[]) as $id (.; del(.enabledPlugins[$id]))
        | del(.extraKnownMarketplaces.joseki)
        | if any(.enabledPlugins // {} | keys[]; endswith("@claude-plugins-official"))
          then . else del(.extraKnownMarketplaces["claude-plugins-official"]) end' \
        "$DEST/settings.json" "$SRC/settings.json" >"$_tmp" ||
        { rm -f "$_tmp"; die "$DEST/settings.json をマージできなかった。"; }
    mv -f "$_tmp" "$DEST/settings.json"
else
    cp -f "$SRC/settings.json" "$DEST/"
fi
# DEST が空でも / を消しに行かないように :? を噛ませる。
rm -rf "${DEST:?}/scripts"
cp -rf "$SRC/scripts" "$DEST/"

# rules/context7.md は context7 MCP の instructions と context7-mcp skill に
# 中身が被るので廃止した。rules はもう配らないので、残っていれば消す。
rm -f "$DEST/rules/context7.md"
rmdir "$DEST/rules" 2>/dev/null || true

# skills/synced は claude.ai のアカウントから同期されるスキルなので残し、
# それ以外を入れ替える。agent-skills/ は Codex と共通、.claude/skills/ は Claude 専用。
mkdir -p "$DEST/skills"
find "${DEST:?}/skills" -mindepth 1 -maxdepth 1 ! -name synced -exec rm -rf {} +
cp -rf "$ROOT_DIR/agent-skills/." "$DEST/skills/"
cp -rf "$SRC/skills/." "$DEST/skills/"
chmod +x "$DEST/scripts/"*.sh

# context7 MCP は以前 joseki が持っていたので、ユーザースコープで登録する。
# npm / npx は入れていない (install-pnpm.sh) ので pnpm dlx で起動する。
if [ -n "$HAS_CLAUDE" ]; then
    # mise で node を入れていた頃に npx で登録したものは pnpm dlx に差し替える。
    if claude mcp get context7 2>/dev/null | grep -q '^ *Command: npx$'; then
        claude mcp remove --scope user context7
    fi
    claude mcp get context7 >/dev/null 2>&1 ||
        claude mcp add --scope user context7 -- pnpm dlx @upstash/context7-mcp
else
    note "claude が無いので context7 MCP を登録していない。install-claude.sh のあとで claude-config をもう一度実行する。"
fi

log "$DEST に設定を配置した。"
