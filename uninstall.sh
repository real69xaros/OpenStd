#!/usr/bin/env bash
# Removes OpenStd's own program files. Roblox, Studio and their settings are left where they are.
set -euo pipefail
share=$HOME/.local/share data=${XDG_DATA_HOME:-$HOME/.local/share}/openstd
rm -f "$HOME/.local/bin/openstd" "$share"/applications/{openstd,local.openstd.player,local.openstd.studio}.desktop \
  "$share"/icons/hicolor/*/apps/openstd.png "$share/mime/packages/openstd.xml" "$data/logo.png"
rm -f "$data"/lib/openstd/*.py "$data"/runtime/rosemary "$data"/runtime/*.{txt,commit} "$data"/runtime/openfg/*
echo "OpenStd is removed."
echo "Still here, delete them yourself if you want: $data (Roblox, Studio, local plugins) and ~/.config/openstd (settings)"
