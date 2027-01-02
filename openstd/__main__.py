"""openstd            open the window
openstd player     start Roblox          openstd player PLACE_ID
openstd studio     start Roblox Studio   openstd studio PLACE_ID [UNIVERSE_ID] | file.rbxl
openstd LINK       a roblox: or roblox-studio: link, or a place file
openstd free       compress the memory Studio (and Roblox) are not using
openstd status     what is open, its memory and its last reported frame rate
openstd preset [NAME]   list the presets, or use one
openstd import-stud     copy Studio settings and plugins from Stud (not the sign-in)"""
import os
import shutil
import subprocess
import sys

from . import engine
from .settings import PRESETS, PRODUCTS, Settings


def notify(text):
    print(text, flush=True)
    if not sys.stdout.isatty() and shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "OpenStd", "-i", "openstd", "OpenStd", text], check=False)


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("", [])
    if not cmd or cmd == "app":
        from .app import App
        return App().run([sys.argv[0]])
    if cmd in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if cmd in PRODUCTS:
        link = args[0] if args else ""
        if link.isdigit():
            link = engine.link_for(cmd, link, args[1] if len(args) > 1 and args[1].isdigit() else None)
        elif link:
            if engine.product_of(link) != cmd:
                raise engine.Problem("Αυτός ο σύνδεσμος είναι για το άλλο πρόγραμμα.")
            link = os.path.abspath(link) if os.path.exists(link) else link
        return engine.run(cmd, link, lambda text: print(text, flush=True))
    if cmd == "free":
        done = False
        for p in PRODUCTS:
            if engine.running(p):
                before, after = engine.free_now(p)
                notify(f"{engine.PRODUCTS[p]['name']}: {before} → {after} MB")
                done = True
        if not done:
            raise engine.Problem("Δεν είναι ανοιχτό ούτε το Roblox ούτε το Studio.")
        return 0
    if cmd == "status":
        open_now = engine.running_all()
        for p in PRODUCTS:
            pids, name = open_now.get(p, []), engine.PRODUCTS[p]["name"]
            if not pids:
                print(f"{name}: κλειστό")
                continue
            _, ram, zram = engine.memory_of(pids)
            h = engine.health(p)
            print(f"{name}{f' ({len(pids)} ανοιχτά)' if len(pids) > 1 else ''}: {ram} MB RAM, {zram} MB συμπιεσμένα" + (f", {h['fps']} FPS" if h else "") + (f", {h['vram']} GB μνήμη κάρτας" if h and h["vram"] else ""))
        return 0
    if cmd == "preset":
        if not args:
            print("\n".join(PRESETS))
            return 0
        if args[0] not in PRESETS:
            raise engine.Problem("Δεν υπάρχει τέτοιο προφίλ. Υπάρχουν: " + ", ".join(PRESETS))
        s = Settings()
        s.preset(args[0])
        s.save()
        engine.write_look(s)
        print(f"Προφίλ: {args[0]}")
        return 0
    if cmd == "import-stud":
        print(f"Αντιγράφηκαν {engine.import_stud()} αρχεία.")
        return 0
    if os.path.exists(cmd) or ":" in cmd:
        product = engine.product_of(cmd)
        return engine.run(product, os.path.abspath(cmd) if os.path.exists(cmd) else cmd)
    print(__doc__)
    return 2


def entry():
    try:
        return main(sys.argv[1:])
    except engine.Problem as e:
        notify(str(e))
        return 1


if __name__ == "__main__":
    sys.exit(entry())
