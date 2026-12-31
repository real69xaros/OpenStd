#!/usr/bin/env bash
# Installs OpenStd for the current user. No root needed. Run again to update.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

missing=0
need() { echo "missing: $1"; missing=1; }
python3 - <<'PY' || need "Python 3 with PyGObject, pycairo, GTK 4 and libadwaita 1.4 or newer"
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_foreign("cairo")
from gi.repository import Adw
assert hasattr(Adw, "SwitchRow") and hasattr(Adw, "SpinRow")
PY
command -v flatpak >/dev/null || need "flatpak"
flatpak info io.github.catpieleaf.Stud >/dev/null 2>&1 || need "Stud (flatpak install flathub io.github.catpieleaf.Stud)"
[ "$missing" = 0 ] || exit 1
[ -f /sys/fs/cgroup/cgroup.controllers ] || echo "note: no cgroup v2, so memory trimming will not work"
[ "$(wc -l < /proc/swaps)" -gt 1 ] || echo "note: no swap found; turn on zram, or there is nowhere to move idle memory"

share=$HOME/.local/share
install -Dm755 bin/openstd "$HOME/.local/bin/openstd"
install -Dm644 app/app.py "$share/openstd/app.py"
install -Dm644 data/openstd.png "$share/openstd/logo.png"
install -Dm644 data/openstd.png "$share/icons/hicolor/512x512/apps/openstd.png"
mkdir -p "$share/applications"
sed "s|@HOME@|$HOME|g" data/openstd.desktop.in > "$share/applications/openstd.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$share/applications" || true
echo "OpenStd is installed. Open it from your app menu."
