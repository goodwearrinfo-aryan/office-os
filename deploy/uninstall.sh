#!/bin/sh
# Stop the Office OS LaunchAgents (API and notices) and remove their plists.
# Leaves logs, tokens and the repo alone.
set -eu
for LABEL in com.aryan.office-os com.aryan.office-os.notify; do
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
done
echo "Office OS LaunchAgents removed."
