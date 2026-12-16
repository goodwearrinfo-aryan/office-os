#!/bin/sh
# Desktop notices on macOS when something new needs you (Duet requests, failed or stuck tasks).
#   deploy/install-notify.sh [seconds]   default: check every 300 seconds
# Read-only: it reads the brain and shows a notice. Remove with deploy/uninstall.sh.
set -eu
EVERY="${1:-300}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PY="$(command -v python3)"
LABEL="com.aryan.office-os.notify"
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"

cd "$REPO"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
"$PY" -m office_os notify-plist --every "$EVERY" --python "$PY" > "$DEST.tmp"
mv "$DEST.tmp" "$DEST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DEST"
echo "Office OS notices are on, checking every $EVERY seconds (log: ~/Library/Logs/office-os-notify.log)"
