# shellcheck shell=sh
#
# 各インストールスクリプトから読み込む共通処理。
#
#   ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
#   . "$ROOT_DIR/lib/common.sh"
#
# 単体で実行するものではない。
#

BASHRC="${BASHRC:-$HOME/.bashrc}"

# ---------------------------------------------------------------- メッセージ

log() {
    echo "$@"
}

warn() {
    echo "$@" >&2
}

die() {
    echo "$@" >&2
    exit 1
}

# 「次のログインから有効」のような、最後にまとめて見せたい注意書きを溜める。
#
#   note "docker グループの反映は次のログインから。"
#
# setup.sh から呼ばれたときは setup.sh の最後に、
# 個別のスクリプトを直接叩いたときはそのスクリプトの最後にまとめて出る。
note() {
    if ! grep -qxF "$*" "$NOTES_FILE" 2>/dev/null; then
        echo "$*" >> "$NOTES_FILE"
    fi
}

print_notes() {
    [ -s "$NOTES_FILE" ] || return 0
    echo
    echo "=== セットアップ後のメモ ==="
    cat "$NOTES_FILE"
    : > "$NOTES_FILE"
}

# 最初に common.sh を読んだプロセス (通常は setup.sh) が note の置き場を作り、
# 終了時にまとめて出す。子プロセスは NOTES_FILE を引き継いで書き足すだけ。
if [ -z "${NOTES_FILE:-}" ]; then
    NOTES_FILE=$(mktemp)
    export NOTES_FILE
    trap 'print_notes; rm -f "$NOTES_FILE"' EXIT
fi

# ------------------------------------------------------------------ ロケール

# ロケールが生成済みか (ja_JP.UTF-8 と ja_JP.utf8 のような表記揺れを吸収する)。
locale_available() {
    _want=$(echo "$1" | tr '[:upper:]' '[:lower:]' | sed 's/utf-8$/utf8/')
    locale -a 2>/dev/null | tr '[:upper:]' '[:lower:]' | grep -qx "$_want"
}

# 環境の LANG / LC_ALL が未生成のロケールを指していると、perl で書かれた
# update-locale などが実行のたびに "Setting locale failed" を吐く。
# Proxmox の LXC テンプレートは /etc/default/locale が en_US.UTF-8 なのに
# 生成済みなのは C.UTF-8 だけ、という組み合わせでこれに当たる
# (su - のログインで pam_env が /etc/default/locale を読み込むため)。
# セットアップの間だけ必ずあるロケールに落とす。恒久的な既定は
# install-locale.sh が /etc/default/locale に書くので次のログインから効く。
if locale_available C.UTF-8; then
    _FALLBACK_LOCALE=C.UTF-8
else
    _FALLBACK_LOCALE=C
fi

if [ -n "${LC_ALL:-}" ] && ! locale_available "$LC_ALL"; then
    warn "LC_ALL=$LC_ALL は生成されていないので $_FALLBACK_LOCALE で進める。"
    LC_ALL=$_FALLBACK_LOCALE
    export LC_ALL
fi

if [ -n "${LANG:-}" ] && ! locale_available "$LANG"; then
    warn "LANG=$LANG は生成されていないので $_FALLBACK_LOCALE で進める。"
    LANG=$_FALLBACK_LOCALE
    export LANG
fi

# ------------------------------------------------------------------ コマンド

# 必要なコマンドが無ければ止める。
require_cmd() {
    for _cmd in "$@"; do
        command -v "$_cmd" >/dev/null 2>&1 ||
            die "$_cmd が無い。先に ./install-packages.sh を実行する。"
    done
}

# apt の索引更新。1プロセスにつき1回だけ走る (force を渡すと必ず走る)。
apt_update() {
    if [ "${1:-}" = force ] || [ -z "${_APT_UPDATED:-}" ]; then
        sudo apt-get update
        _APT_UPDATED=1
    fi
}

# apt でパッケージを入れる。索引更新と noninteractive はここで面倒を見る。
apt_install() {
    [ $# -gt 0 ] || return 0
    apt_update
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
}

# ------------------------------------------------------------------- .bashrc

# ~/.bashrc の管理ブロックを冪等に書く。中身は標準入力から渡す。
#
#   ensure_bashrc_block pnpm <<'BLOCK'
#   export PNPM_HOME="$HOME/.local/share/pnpm"
#   BLOCK
#
# マーカー行で囲むので、再実行しても重複せず、内容が変われば差し替わる。
# 中身が同じときは何もしない (ブロックの順序を保つため)。
ensure_bashrc_block() {
    _name=$1
    _begin="# >>> ubuntu-setup: $_name >>>"
    _end="# <<< ubuntu-setup: $_name <<<"

    _new=$(mktemp)
    cat > "$_new"

    # マーカーを使っていなかった頃のブロックが残っていれば消す。
    remove_legacy_bashrc_block "$_name"

    if [ -f "$BASHRC" ] && grep -qF "$_begin" "$BASHRC"; then
        _cur=$(mktemp)
        awk -v b="$_begin" -v e="$_end" '
            index($0, b) == 1 { f = 1; next }
            index($0, e) == 1 { f = 0; next }
            f { print }
        ' "$BASHRC" > "$_cur"

        if cmp -s "$_cur" "$_new"; then
            rm -f "$_cur" "$_new"
            return 0
        fi
        rm -f "$_cur"

        _tmp=$(mktemp)
        awk -v b="$_begin" -v e="$_end" '
            index($0, b) == 1 { skip = 1; next }
            index($0, e) == 1 { skip = 0; next }
            skip { next }
            { print }
        ' "$BASHRC" > "$_tmp"
        cat "$_tmp" > "$BASHRC"
        rm -f "$_tmp"
        _verb="更新した"
    else
        _verb="追記した"
    fi

    _strip_trailing_blank_lines
    {
        printf '\n%s\n' "$_begin"
        cat "$_new"
        printf '%s\n' "$_end"
    } >> "$BASHRC"
    rm -f "$_new"

    log "$BASHRC の $_name ブロックを$_verb。"
}

# 末尾の空行を落とす (ブロックを足すたびに空行が増えないように)。
_strip_trailing_blank_lines() {
    [ -f "$BASHRC" ] || return 0
    _tmp=$(mktemp)
    awk '
        { line[NR] = $0; if ($0 ~ /[^[:space:]]/) last = NR }
        END { for (i = 1; i <= last; i++) print line[i] }
    ' "$BASHRC" > "$_tmp"
    cat "$_tmp" > "$BASHRC"
    rm -f "$_tmp"
}

# ~/.bashrc の管理ブロックを消す。
remove_bashrc_block() {
    _name=$1
    _begin="# >>> ubuntu-setup: $_name >>>"
    _end="# <<< ubuntu-setup: $_name <<<"

    [ -f "$BASHRC" ] || return 0
    grep -qF "$_begin" "$BASHRC" || return 0

    _tmp=$(mktemp)
    awk -v b="$_begin" -v e="$_end" '
        index($0, b) == 1 { skip = 1; next }
        index($0, e) == 1 { skip = 0; next }
        skip { next }
        { print }
    ' "$BASHRC" > "$_tmp"
    cat "$_tmp" > "$BASHRC"
    rm -f "$_tmp"

    log "$BASHRC の $_name ブロックを削除した。"
}

# 旧形式 (`# ubuntu-setup: <name>` から次の空行まで) のブロックを消す。
# 昔のスクリプトで追記したものを片付けるための移行用。
remove_legacy_bashrc_block() {
    _name=$1
    _marker="# ubuntu-setup: $_name"

    [ -f "$BASHRC" ] || return 0
    grep -qxF "$_marker" "$BASHRC" || return 0

    _tmp=$(mktemp)
    awk -v m="$_marker" '
        $0 == m { skip = 1; next }
        skip && $0 ~ /^[[:space:]]*$/ { skip = 0; next }
        skip { next }
        { print }
    ' "$BASHRC" > "$_tmp"
    cat "$_tmp" > "$BASHRC"
    rm -f "$_tmp"

    log "$BASHRC の旧 $_name ブロックを削除した。"
}

# ~/.local/bin を PATH に通す。claude が使う。
ensure_local_bin() {
    remove_legacy_bashrc_block claude
    ensure_bashrc_block local-bin <<'BLOCK'
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) PATH="$HOME/.local/bin:$PATH" ;;
esac
export PATH
BLOCK
}

# ------------------------------------------------------- エージェントの skill

# install_skills <配置先>
# リポジトリにある名前の skill だけを入れ替え、利用者や Orca が置いたものは残す。
install_skills() {
    mkdir -p "$1"
    # リポジトリから外した skill は名前を挙げて消す。
    for _name in git-workflow frontend-patterns security-review e2e-testing github-ops \
        postgres-patterns codex-review; do
        rm -rf "${1:?}/$_name"
    done
    for _skill in "$ROOT_DIR"/agent-skills/*/; do
        _name=$(basename "$_skill")
        rm -rf "${1:?}/$_name"
        cp -rf "$_skill" "$1/$_name"
    done
}

# ------------------------------------------------------- エージェントの共通指示

# write_instructions <配置先> [RTK の本文ファイル]
# 共通指示をマーカーで囲み、再実行時に差し替える。利用者が書いた行は残す。
# RTK を配る Claude と Codex だけは、旧版や rtk init が足した参照も消す。
write_instructions() {
    _dest=$1
    shift
    _with_rtk=$#
    set -- "$@" "$ROOT_DIR/config/INPUT.md" "$ROOT_DIR/config/WORKFLOW.md" "$ROOT_DIR/config/ORCA.md"
    _begin='<!-- >>> ubuntu-setup: instructions >>> -->'
    _end='<!-- <<< ubuntu-setup: instructions <<< -->'
    _dir=$(dirname "$_dest")

    _tmp=$(mktemp)
    if [ -f "$_dest" ]; then
        awk -v b="$_begin" -v e="$_end" -v dir="$_dir" -v rtk="$_with_rtk" '
            $0 == b { skip = 1; next }
            $0 == e { skip = 0; next }
            skip { next }
            rtk && ($0 == "@RTK.md" || $0 == "@" dir "/RTK.md") { next }
            rtk && ($0 == "@INPUT.md" || $0 == "@" dir "/INPUT.md") { next }
            !n && $0 !~ /[^[:space:]]/ { next }
            { line[++n] = $0; if ($0 ~ /[^[:space:]]/) last = n }
            END { for (i = 1; i <= last; i++) print line[i]; if (last) print "" }
        ' "$_dest" > "$_tmp"
    fi
    {
        printf '%s\n' "$_begin"
        _sep=
        for _src in "$@"; do
            printf '%s' "$_sep"
            cat "$_src"
            _sep='
'
        done
        printf '%s\n' "$_end"
    } >> "$_tmp"
    cat "$_tmp" > "$_dest"
    rm -f "$_tmp"
}
