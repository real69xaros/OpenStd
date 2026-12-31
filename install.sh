#!/usr/bin/env bash
# Installs OpenStd for the current user. No root needed. Run again to update.
#   ./install.sh                build what is missing, then install
#   ./install.sh --app-only     only the launcher, not the runtime
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

# Pinned, so every install runs the code that was tested.
ROSEMARY_URL=https://github.com/CatPieLeaf/rosemary-stud.git ROSEMARY_COMMIT=3b792aa3057d697f299eff5f2b3d599a40b6f78a
OPENFG_URL=https://github.com/sky-is-green/openfg.git OPENFG_COMMIT=a0170321be9ef92db36b5b28d6635afc718eaeeb

share=${XDG_DATA_HOME:-$HOME/.local/share}/openstd
build=${XDG_CACHE_HOME:-$HOME/.cache}/openstd-build
missing=0
need() { echo "missing: $1"; missing=1; }
have() { command -v "$1" >/dev/null || need "$1"; }
python3 - <<'PY' 2>/dev/null || need "Python 3.11 or newer with PyGObject, pycairo, GTK 4 and libadwaita 1.4 or newer"
import sys, gi
assert sys.version_info >= (3, 11)
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_foreign("cairo")
from gi.repository import Adw
assert hasattr(Adw, "SwitchRow") and hasattr(Adw, "SpinRow")
PY
runtime=1; [ "${1:-}" = --app-only ] && runtime=0
if [ "$runtime" = 1 ]; then for c in git cargo clang ld.lld glslc glslang; do have "$c"; done; fi
[ "$missing" = 0 ] || exit 1
libs=$(ldconfig -p)
[[ $libs == *libSDL3.so* ]] || echo "note: SDL 3 not found; Roblox needs it to open a window"
[[ $libs == *libWPEWebKit-2.0* ]] || echo "note: WPE WebKit not found; Roblox needs it for its sign-in pages (Arch: sudo pacman -S wpewebkit)"
[ "$(wc -l < /proc/swaps)" -gt 1 ] || echo "note: no swap found; turn on zram, or there is nowhere to move idle memory"

source_of() { # url, commit, folder: the exact commit, fetched into a folder we own
  [ -d "$3/.git" ] || git init -q "$3"
  [ "$(git -C "$3" rev-parse -q --verify HEAD 2>/dev/null)" = "$2" ] && return
  git -C "$3" fetch -q --depth 1 "$1" "$2"
  git -C "$3" checkout -qf FETCH_HEAD
}
put() { install -D "-m$1" "$2" "$3.new"; mv -f "$3.new" "$3"; } # safe while the old file is running
if [ "$runtime" = 1 ]; then
  mkdir -p "$build"
  rosemary_id="$ROSEMARY_COMMIT $(cat patches/rosemary-*.patch | sha256sum | cut -c1-16)"
  if [ "$(cat "$share/runtime/rosemary.commit" 2>/dev/null)" != "$rosemary_id" ]; then
    echo "Building Rosemary. The first time takes a while."
    source_of "$ROSEMARY_URL" "$ROSEMARY_COMMIT" "$build/rosemary"
    git -C "$build/rosemary" checkout -q -- .
    for p in patches/rosemary-*.patch; do git -C "$build/rosemary" apply "$PWD/$p"; done
    jobs=$(( $(nproc) / 2 )); [ "$jobs" -gt 0 ] || jobs=1
    ( cd "$build/rosemary"
      RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C target-cpu=${OPENSTD_CPU:-x86-64-v3}" \
        nice -n 19 cargo build --release --locked --bin rosemary -j "$jobs" --target-dir "$build/target" )
    put 755 "$build/target/release/rosemary" "$share/runtime/rosemary"
    put 644 "$build/rosemary/LICENSE" "$share/runtime/LICENSE-Rosemary.txt"
    echo "$rosemary_id" > "$share/runtime/rosemary.commit"
  fi
  if [ "$(cat "$share/runtime/openfg.commit" 2>/dev/null)" != "$OPENFG_COMMIT" ]; then
    echo "Building OpenFG."
    source_of "$OPENFG_URL" "$OPENFG_COMMIT" "$build/openfg-src"
    nice -n 19 scripts/build-openfg.sh "$build/openfg-src" "$build/openfg" >/dev/null
    for f in "$build"/openfg/*; do put 644 "$f" "$share/runtime/openfg/$(basename "$f")"; done
    echo "$OPENFG_COMMIT" > "$share/runtime/openfg.commit"
  fi
fi

mkdir -p "$share/lib/openstd"
install -m644 openstd/*.py "$share/lib/openstd/"
put 644 data/openstd.png "$share/logo.png"
put 755 bin/openstd "$HOME/.local/bin/openstd"
apps=$HOME/.local/share/applications
install -Dm644 data/openstd.png "$HOME/.local/share/icons/hicolor/512x512/apps/openstd.png"
mkdir -p "$apps" "$HOME/.local/share/mime/packages"
for f in openstd local.openstd.player local.openstd.studio; do sed "s|@HOME@|$HOME|g" "data/$f.desktop.in" > "$apps/$f.desktop"; done
install -m644 data/openstd-mime.xml "$HOME/.local/share/mime/packages/openstd.xml"
command -v update-mime-database >/dev/null && update-mime-database "$HOME/.local/share/mime" >/dev/null 2>&1 || true
command -v update-desktop-database >/dev/null && update-desktop-database "$apps" || true
echo "OpenStd is installed. Open it from your app menu."
