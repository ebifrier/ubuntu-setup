#!/bin/sh
# Antigravity には共通指示だけを配置する。
set -e

ROOT_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT_DIR/lib/common.sh"

mkdir -p "$HOME/.gemini"
write_instructions "$HOME/.gemini/GEMINI.md"
log "$HOME/.gemini/GEMINI.md に Antigravity の共通指示を配置した。"
