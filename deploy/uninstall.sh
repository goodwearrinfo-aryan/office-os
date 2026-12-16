#!/bin/sh
# Stop the Office OS LaunchAgent and remove its plist. Leaves logs and the repo alone.
set -eu
LABEL="com.aryan.office-os"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "Office OS LaunchAgent removed."
