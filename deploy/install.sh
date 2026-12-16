#!/bin/sh
# Install the Office OS API as a LaunchAgent on macOS (loopback only).
#   deploy/install.sh [port]          default port 4748 (Tailscale holds 4747 on the mini)
# It listens on 127.0.0.1 only. Writes and /mcp need a token: make one with
# `python3 -m office_os token add NAME` (or set OFFICE_OS_TOKEN_FILE for the older single token).
set -eu
PORT="${1:-4748}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PY="$(command -v python3)"
LABEL="com.aryan.office-os"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

cd "$REPO"
"$PY" -m office_os doctor --no-port || echo "doctor reported problems; installing anyway"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
TOKEN_ARG=""
if [ -n "${OFFICE_OS_TOKEN_FILE:-}" ]; then TOKEN_ARG="--token-file $OFFICE_OS_TOKEN_FILE"; fi
# shellcheck disable=SC2086
"$PY" -m office_os service-plist --port "$PORT" --python "$PY" $TOKEN_ARG > "$DEST.tmp"
mv "$DEST.tmp" "$DEST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DEST"
echo "Office OS is running at http://127.0.0.1:$PORT (log: ~/Library/Logs/office-os.log)"
