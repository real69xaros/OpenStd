#!/usr/bin/env bash
# Removes OpenStd. Stud, Studio and your places are not touched.
set -euo pipefail
share=$HOME/.local/share
rm -f "$HOME/.local/bin/openstd" "$share/applications/openstd.desktop" "$share"/icons/hicolor/*/apps/openstd.png
rm -rf "$share/openstd"
echo "OpenStd is removed. Your settings are still in ~/.config/openstd."
