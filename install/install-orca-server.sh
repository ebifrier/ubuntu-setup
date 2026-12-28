#!/bin/sh
#
# Orca (https://orca.dev) のサーバー単体版を公式の GitHub Releases から入れる。
# デスクトップ版の .deb と違い、GTK や X11 が要らない。
#
#   install/install-orca-server.sh                     # 最新版
#   install/install-orca-server.sh 1.4.324             # バージョン指定
#   install/install-orca-server.sh --service           # 入れて常駐させる
#   install/install-orca-server.sh 1.4.324 --service --bind 100.64.1.20
#
# --service より後ろの引数は `orca-ide serve service install` にそのまま渡す。
#
# /opt/orca-server に入り、/usr/local/bin/orca-ide から辿れるようになる。
# サーバーは既定で全インターフェースで待ち受けるので、--service を付けない限り
# 常駐はさせない (setup.sh からは付けずに呼ばれる)。
#
set -e

ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT_DIR/lib/common.sh"

RELEASES_URL=https://github.com/stablyai/orca/releases
INSTALL_DIR=/opt/orca-server
BIN=/usr/local/bin/orca-ide
UNIT=orca-serve.service
PORT=6768

VERSION=
case "${1:-}" in
    ''|-*) ;;
    *) VERSION=${1#v}; shift ;;
esac

SERVICE=
case "${1:-}" in
    '') ;;
    --service) SERVICE=1; shift ;;
    *) die "usage: $0 [バージョン] [--service [orca-ide serve service install の引数...]]" ;;
esac

ARCH=$(uname -m)
case "$ARCH" in
    x86_64) ARCH=x64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    *) die "Orca のサーバー版が対応していない CPU: $ARCH" ;;
esac

# 別の方法で入れた orca-ide は上書きしない。
if [ -e "$BIN" ] || [ -L "$BIN" ]; then
    [ "$(readlink "$BIN")" = "$INSTALL_DIR/bin/orca-ide" ] ||
        die "$BIN が既にある。このスクリプトが作ったものではないので、確認して退けてから流し直す。"
fi

# su - などで入ると XDG_RUNTIME_DIR が無く、systemctl --user が繋がらない。
XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export XDG_RUNTIME_DIR

apt_install ca-certificates curl

# latest は最新版の releases/tag/v<版> に転送されるので、そこから版を拾う。
if [ -z "$VERSION" ]; then
    _url=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$RELEASES_URL/latest")
    VERSION=${_url##*/v}
    [ "$VERSION" != "$_url" ] || die "Orca の最新版を特定できなかった: $_url"
fi

if grep -qxF "orca $VERSION" "$INSTALL_DIR/VERSION" 2>/dev/null; then
    log "Orca サーバー $VERSION は導入済み。"
else
    ARCHIVE="orca-server-linux-$ARCH.tar.gz"
    SUMS=orca-server-sha256sums.txt

    # common.sh が EXIT に print_notes を張っているので、trap は使わずに片付ける。
    WORK_DIR=$(mktemp -d)
    if ! (
        cd "$WORK_DIR" &&
            curl -fsSL -O "$RELEASES_URL/download/v$VERSION/$ARCHIVE" \
                -O "$RELEASES_URL/download/v$VERSION/$SUMS" --fail-early &&
            sha256sum --check --strict --ignore-missing "$SUMS"
    ); then
        rm -rf "$WORK_DIR"
        die "Orca サーバー $VERSION の取得かチェックサムの照合に失敗した。"
    fi

    # 隣に展開し終えてから入れ替える。途中で失敗しても今の版は残る。
    sudo rm -rf "$INSTALL_DIR.new"
    sudo mkdir -p "$INSTALL_DIR.new"
    sudo tar -xzf "$WORK_DIR/$ARCHIVE" -C "$INSTALL_DIR.new" \
        --strip-components=1 --no-same-owner
    rm -rf "$WORK_DIR"

    # 動かしたまま差し替えない。止めても端末とその中のエージェントは残る。
    RESTART=
    if systemctl --user is-active --quiet "$UNIT" 2>/dev/null; then
        systemctl --user stop "$UNIT"
        RESTART=1
    fi

    sudo rm -rf "$INSTALL_DIR"
    sudo mv "$INSTALL_DIR.new" "$INSTALL_DIR"

    if [ -n "$RESTART" ]; then
        # ユニットの起動回数の上限 (15分に5回) に当たると止まったままになるので、
        # 数え直させてから起動する。
        systemctl --user reset-failed "$UNIT" 2>/dev/null || true
        systemctl --user start "$UNIT"
        log "$UNIT を再起動した。"
    fi
fi

sudo ln -sfn "$INSTALL_DIR/bin/orca-ide" "$BIN"

"$BIN" --version

if [ -n "$SERVICE" ]; then
    # ログアウト後も動かし続ける。
    sudo loginctl enable-linger "$(id -un)"

    # ユニットには今の PATH がそのまま焼き込まれる。実行したシェルに左右されず
    # claude / codex / node が見つかるように、ここで決めた値を渡す。
    PATH="$HOME/.local/bin:$HOME/.local/share/pnpm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin" \
        "$BIN" serve service install --command "$BIN" --port "$PORT" "$@"

    note "Orca サーバーが常駐している。'orca-ide pair --address <サーバーのIP>' のリンクを手元の Orca の Settings → Remote Orca Servers に貼って繋ぐ (リンクはパスワードと同じ扱い)。"
elif [ ! -f "$HOME/.config/systemd/user/$UNIT" ]; then
    note "Orca サーバーは入れただけで動いていない。常駐させるなら install/install-orca-server.sh --service。"
fi
