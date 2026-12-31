#!/usr/bin/env python3
"""OpenStd: a launcher and control panel for Roblox Studio running on Stud."""
import json
import os
import re
import subprocess
import sys
from collections import deque
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_foreign("cairo")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

HOME = Path.home()
CLI = str(HOME / ".local/bin/openstd")
CONF_DIR = HOME / ".config/openstd"
APP_CONF, WATCH_CONF = CONF_DIR / "app.json", CONF_DIR / "watch.conf"
STUD = HOME / ".var/app/io.github.catpieleaf.Stud"
FLAGS = STUD / "config/stud/studio-flags.json"
STUD_CONF = STUD / "config/stud/config.json"
STUDIO_LOGS = STUD / ".local/state/stud/logs"

STUDIO_RE = re.compile(r"MacOS/RobloxStudio( |$)")
PLAYER_RE = re.compile(r"MacOS/RobloxPlayer( |$)")
ANALYSIS_RE = re.compile(r'(<bool name="Enable Script Analysis">)(true|false)(</bool>)')

DEFAULTS = {
    "place_name": "", "place_id": "", "universe_id": "",
    "target_mb": 2500, "auto": True,
    "analysis": False, "quality": 0, "msaa": 0, "grass": True, "sky": True, "lighting": True,
    "bg_fps": 60, "gamemode": True, "mangohud": False,
}
PRESETS = {
    "Ελαφρύ": dict(target_mb=2000, auto=True, analysis=False, quality=1, msaa=1, grass=False, sky=False, lighting=False),
    "Ισορροπία": dict(target_mb=2500, auto=True, analysis=False, quality=8, msaa=1, grass=False, sky=True, lighting=True),
    "Ποιότητα": dict(target_mb=4000, auto=True, analysis=False, quality=0, msaa=0, grass=True, sky=True, lighting=True),
}
MSAA = [0, 1, 2, 4]
IN_FILES = ("analysis", "quality", "msaa", "grass", "sky", "lighting", "bg_fps", "gamemode", "mangohud")

CSS = """
window { background: #141c28; color: #e8edf4; }
headerbar { background: transparent; box-shadow: none; }
.side { background: #1c2636; border-right: 1px solid #2d3a4f; padding: 8px 28px 28px 28px; }
.place { font-size: 34px; font-weight: 800; }
.brand { font-size: 22px; font-weight: 800; }
.muted { color: #a3b1c4; }
.state { font-weight: 600; color: #a3b1c4; }
.state.on { color: #5dcfbe; }
.big { font-size: 60px; font-weight: 300; font-feature-settings: "tnum"; }
.num { font-weight: 700; font-feature-settings: "tnum"; }
.launch { background: #f5a011; color: #141c28; font-size: 17px; font-weight: 700; padding: 15px; border-radius: 10px; }
.launch:hover { background: #fab94f; }
.launch:active { background: #e08520; }
.launch:disabled { background: #2a3649; color: #a3b1c4; opacity: 1; filter: none; }
.plain { background: #2a3649; color: #e8edf4; padding: 10px; border-radius: 10px; font-weight: 600; }
.plain:hover { background: #35445b; }
.plain:disabled { color: #8fa0b6; opacity: 1; filter: none; }
button:focus-visible { outline: 2px solid #5dcfbe; outline-offset: 2px; }
.warn { background: #3a2f1c; color: #fbcf83; padding: 10px 12px; border-radius: 8px; }
.pending { color: #5dcfbe; }
preferencesgroup .card, list.boxed-list { background: #1c2636; }
"""


def write_atomic(path, text):
    tmp = path.with_name(path.name + ".openstd")
    tmp.write_text(text)
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)


def load_json(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def studio_settings():
    """Studio's own settings file; the version number in its name can change."""
    users = STUD / "data/stud/prefix/root/Users"
    found = sorted(users.glob("*/Library/Roblox/GlobalSettings_*.xml"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def scan():
    """(studio pid, player pid, is any Stud process open)"""
    studio = player = None
    stud = False
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
        except OSError:
            continue
        if "rosemary run" in cmd:
            if STUDIO_RE.search(cmd):
                studio = min(studio or int(d), int(d))
            elif PLAYER_RE.search(cmd):
                player = min(player or int(d), int(d))
        elif cmd == "stud" or cmd.startswith("stud "):
            stud = True
    return studio, player, stud


def proc_mb(pid):
    out = {}
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                k, _, v = line.partition(":")
                if k in ("VmRSS", "VmSwap"):
                    out[k] = int(v.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return out.get("VmRSS", 0), out.get("VmSwap", 0)


def available_mb():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    return 0


def gb(mb):
    return f"{mb / 1024:.1f}".replace(".", ",")


class Settings:
    """What the user picked. Studio's files are the source; changes made while Studio is
    open are kept as pending and written once it has closed."""

    def __init__(self):
        self.v = dict(DEFAULTS)
        saved = load_json(APP_CONF)
        self.pending = bool(saved.get("pending"))
        for k, d in DEFAULTS.items():
            if isinstance(saved.get(k), type(d)):
                self.v[k] = saved[k]
        if not self.pending:
            self.read_files()
        self.save()

    def read_files(self):
        fl, st = load_json(FLAGS), load_json(STUD_CONF)

        def num(key):
            try:
                return int(fl.get(key, 0))
            except (TypeError, ValueError):
                return 0

        def on(key):
            return str(fl.get(key, "")).lower() == "true"

        self.v["quality"] = max(0, min(21, num("DFIntDebugFRMQualityLevelOverride")))
        self.v["msaa"] = num("FIntDebugForceMSAASamples") if num("FIntDebugForceMSAASamples") in MSAA else 0
        self.v["grass"] = "FIntFRMMaxGrassDistance" not in fl
        self.v["sky"] = not on("FFlagDebugSkyGray")
        self.v["lighting"] = not on("DFFlagDebugPauseVoxelizer")
        self.v["bg_fps"] = int(st.get("backgroundFps", 60) or 60)
        self.v["gamemode"] = bool(st.get("gamemode", True))
        self.v["mangohud"] = bool(st.get("mangohud", False))
        path = studio_settings()
        m = ANALYSIS_RE.search(path.read_text()) if path else None
        if m:
            self.v["analysis"] = m.group(2) == "true"

    def save(self):
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        write_atomic(APP_CONF, json.dumps({**self.v, "pending": self.pending}, ensure_ascii=False, indent=2))
        write_atomic(WATCH_CONF, f"TARGET_MB={int(self.v['target_mb'])}\nAUTO={int(self.v['auto'])}\n")

    def apply(self):
        """Write Studio's files. Call only while Studio and Stud are closed."""
        v = self.v
        fl = load_json(FLAGS)
        if FLAGS.exists() and not fl and FLAGS.read_text().strip() not in ("", "{}"):
            raise ValueError("Το studio-flags.json δεν διαβάζεται, οπότε δεν το άλλαξα.")

        def put(key, val):
            if val is None:
                fl.pop(key, None)
            else:
                fl[key] = val

        put("DFIntDebugFRMQualityLevelOverride", str(int(v["quality"])) if v["quality"] else None)
        put("FIntDebugForceMSAASamples", str(v["msaa"]) if v["msaa"] else None)
        for k in ("FIntFRMMinGrassDistance", "FIntFRMMaxGrassDistance"):
            put(k, None if v["grass"] else "0")
        put("FFlagDebugSkyGray", None if v["sky"] else "True")
        put("DFFlagDebugPauseVoxelizer", None if v["lighting"] else "True")
        if fl != load_json(FLAGS):
            write_atomic(FLAGS, json.dumps(fl, indent=4) + "\n")

        st = load_json(STUD_CONF)
        if st:
            new = {**st, "backgroundFps": int(v["bg_fps"]), "gamemode": v["gamemode"], "mangohud": v["mangohud"]}
            if new != st:
                write_atomic(STUD_CONF, json.dumps(new, indent=4, ensure_ascii=False) + "\n")

        path = studio_settings()
        if path:
            old = path.read_text()
            new = ANALYSIS_RE.sub(lambda m: m[1] + ("true" if v["analysis"] else "false") + m[3], old)
            if new != old:
                write_atomic(path, new)
        self.pending = False
        self.save()


class Graph(Gtk.DrawingArea):
    """The last five minutes of Studio's memory: in RAM, and compressed on top."""

    def __init__(self):
        super().__init__(content_height=110, hexpand=True)
        self.data = deque(maxlen=150)
        self.set_draw_func(self.draw)

    def draw(self, _a, cr, w, h):
        cr.set_source_rgb(0.176, 0.227, 0.31)
        cr.set_line_width(1)
        for i in range(4):
            y = round(i * (h - 1) / 3) + 0.5
            cr.move_to(0, y)
            cr.line_to(w, y)
        cr.stroke()
        if len(self.data) < 2:
            return
        top = max(2048, max(a + b for a, b in self.data) * 1.1)
        step = w / (self.data.maxlen - 1)
        x0 = w - step * (len(self.data) - 1)
        for pick, rgb in ((lambda p: p[0] + p[1], (0.11, 0.50, 0.47)), (lambda p: p[0], (0.96, 0.63, 0.067))):
            cr.set_source_rgb(*rgb)
            cr.move_to(x0, h)
            for i, p in enumerate(self.data):
                cr.line_to(x0 + i * step, h - h * pick(p) / top)
            cr.line_to(w, h)
            cr.close_path()
            cr.fill()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="OpenStd", default_width=1020, default_height=720)
        self.s = Settings()
        self.rows, self.loading, self.starting = {}, False, 0
        self.studio = self.player = None
        self.stud = False
        self.toasts = Adw.ToastOverlay()
        split = Gtk.Box()
        split.append(self.build_side())
        split.append(self.build_settings())
        self.toasts.set_child(split)
        self.set_content(self.toasts)
        self.set_size_request(860, 600)
        self.refresh_rows()
        self.tick()
        GLib.timeout_add_seconds(2, self.tick)

    # ---- left: the place, memory, launch
    def build_side(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["side"], width_request=400, hexpand=False)
        side.set_hexpand_set(True)

        def label(text="", *css, **kw):
            return Gtk.Label(label=text, xalign=0, css_classes=list(css), **kw)

        bar = Adw.HeaderBar(show_end_title_buttons=False, title_widget=Gtk.Label())
        side.append(bar)
        brand = Gtk.Box(spacing=12, margin_bottom=18)
        logo = Gtk.Image.new_from_file(str(Path(__file__).with_name("logo.png")))
        logo.set_pixel_size(52)
        brand.append(logo)
        brand.append(label("OpenStd", "brand"))
        side.append(brand)
        self.place = label("", "place", ellipsize=3)
        self.state = label("", "state")
        side.append(self.place)
        side.append(self.state)

        line = Gtk.Box(spacing=10, margin_top=14)
        self.big = label("0,0", "big")
        line.append(self.big)
        line.append(label("GB στη RAM", "muted", valign=Gtk.Align.END, margin_bottom=14))
        side.append(line)
        self.graph = Graph()
        side.append(self.graph)
        nums = Gtk.Box(homogeneous=True, margin_top=6)
        self.zram, self.free = label("", "num"), label("", "num")
        for val, name in ((self.zram, "συμπιεσμένα (zram)"), (self.free, "ελεύθερα στο PC")):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.append(val)
            box.append(label(name, "muted"))
            nums.append(box)
        side.append(nums)

        self.warn = label("", "warn", wrap=True, visible=False, margin_top=8)
        side.append(self.warn)
        side.append(Gtk.Box(vexpand=True))
        self.launch = Gtk.Button(css_classes=["launch"])
        self.launch.connect("clicked", lambda *_: self.start(True))
        side.append(self.launch)
        two = Gtk.Box(spacing=8, homogeneous=True)
        self.home = Gtk.Button(label="Μόνο το Studio", css_classes=["plain"])
        self.home.connect("clicked", lambda *_: self.start(False))
        self.clean = Gtk.Button(label="Καθάρισε RAM", css_classes=["plain"])
        self.clean.connect("clicked", lambda *_: self.trim())
        two.append(self.home)
        two.append(self.clean)
        side.append(two)
        return side

    # ---- right: settings
    def build_settings(self):
        page = Adw.PreferencesPage(hexpand=True, vexpand=True)

        def group(title, desc=None):
            g = Adw.PreferencesGroup(title=title, description=desc)
            page.add(g)
            return g

        def add(g, key, row, prop, to=lambda x: x, back=lambda x: x):
            self.rows[key] = (row, prop, back)
            row.connect(f"notify::{prop}", lambda r, _p: self.changed(key, to(r.get_property(prop))))
            g.add(row)

        def switch(g, key, title, sub):
            add(g, key, Adw.SwitchRow(title=title, subtitle=sub), "active")

        def spin(g, key, title, sub, lo, hi, step):
            row = Adw.SpinRow.new_with_range(lo, hi, step)
            row.set_title(title)
            row.set_subtitle(sub)
            add(g, key, row, "value", int, float)

        g = group("Προφίλ", "Αλλάζει μνήμη και γραφικά μαζί. Μετά μπορείς να πειράξεις ό,τι θέλεις.")
        box = Gtk.Box(spacing=8, homogeneous=True)
        for name, vals in PRESETS.items():
            b = Gtk.Button(label=name, css_classes=["plain"])
            b.connect("clicked", lambda _b, n=name, x=vals: self.preset(n, x))
            box.append(b)
        g.add(box)

        g = group("Μνήμη")
        switch(g, "auto", "Αυτόματος καθαρισμός", "Συμπιέζει τη μνήμη που το Studio δεν χρησιμοποιεί")
        spin(g, "target_mb", "Όριο RAM (MB)", "Ο καθαρισμός ξεκινά πάνω από αυτό. Πολύ χαμηλά μπορεί να φέρει κολλήματα", 1500, 8000, 250)
        switch(g, "analysis", "Script Analysis", "Δείχνει λάθη στον κώδικα. Σε places με χιλιάδες scripts τρώει πολλά GB")

        g = group("Γραφικά του Studio", "Αλλάζουν μόνο ό,τι βλέπεις εσύ, όχι το παιχνίδι. Το Roblox μπορεί να αγνοήσει κάποια από αυτά.")
        spin(g, "quality", "Ποιότητα", "1 = πιο γρήγορα, 21 = πιο όμορφα, 0 = αυτόματα", 0, 21, 1)
        add(g, "msaa", Adw.ComboRow(title="Εξομάλυνση (MSAA)", model=Gtk.StringList.new(["Αυτόματα", "Κλειστή", "2x", "4x"])),
            "selected", lambda i: MSAA[i], lambda x: MSAA.index(x))
        switch(g, "grass", "Γρασίδι", "Γρασίδι πάνω στο terrain")
        switch(g, "sky", "Ουρανός", "Κλειστό: απλός γκρι ουρανός")
        switch(g, "lighting", "Ζωντανός φωτισμός", "Κλειστό: ο φωτισμός δεν ανανεώνεται")

        g = group("Σύστημα", "Ισχύουν και για το Roblox Player, γιατί το Stud έχει κοινές ρυθμίσεις.")
        spin(g, "bg_fps", "FPS στο παρασκήνιο", "Όταν δουλεύεις σε άλλο παράθυρο. Λιγότερα = πιο ήσυχο PC", 5, 240, 5)
        switch(g, "gamemode", "GameMode", "Προτεραιότητα στον επεξεργαστή")
        switch(g, "mangohud", "MangoHud", "FPS και φορτίο πάνω στην εικόνα")

        g = group("Place", "Ποιο place ανοίγει το μεγάλο κουμπί.")
        for key, title in (("place_name", "Όνομα"), ("place_id", "Place ID"), ("universe_id", "Universe ID")):
            add(g, key, Adw.EntryRow(title=title), "text", str.strip)

        g = group("Εργαλεία")
        for title, sub, fn in (
            ("Logs του Stud", "Χρήσιμα αν κάτι κρασάρει", lambda *_: self.open_path(STUDIO_LOGS)),
            ("Φάκελος ρυθμίσεων", "Εκεί είναι και τα backups", lambda *_: self.open_path(FLAGS.parent)),
        ):
            row = Adw.ActionRow(title=title, subtitle=sub, activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", fn)
            g.add(row)

        right = Adw.ToolbarView(hexpand=True)
        self.note = Gtk.Label(css_classes=["pending"])
        right.add_top_bar(Adw.HeaderBar(title_widget=self.note, show_start_title_buttons=False))
        right.set_content(page)
        return right

    def refresh_rows(self):
        self.loading = True
        for key, (row, prop, back) in self.rows.items():
            row.set_property(prop, back(self.s.v[key]))
        self.loading = False

    def changed(self, key, value):
        if self.loading or self.s.v[key] == value:
            return
        self.s.v[key] = value
        if key in IN_FILES:
            self.s.pending = True
        self.s.save()
        self.apply_if_closed()
        self.show_state()

    def preset(self, name, vals):
        self.s.v.update(vals)
        self.s.pending = True
        self.s.save()
        self.refresh_rows()
        self.apply_if_closed()
        self.show_state()
        self.toast(f"Προφίλ: {name}")

    def apply_if_closed(self):
        if self.s.pending and not (self.studio or self.stud or self.starting):
            try:
                self.s.apply()
            except (OSError, ValueError) as e:
                self.toast(f"Οι ρυθμίσεις δεν γράφτηκαν: {e}")

    # ---- actions
    def start(self, place):
        args = [CLI, "run"]
        if place:
            pid, uid = self.s.v["place_id"], self.s.v["universe_id"]
            if not pid or not uid:
                self.toast("Βάλε πρώτα Place ID και Universe ID, κάτω δεξιά στο «Place».")
                return
            if not re.fullmatch(r"[0-9]{1,20}", pid) or not re.fullmatch(r"[0-9]{1,20}", uid):
                self.toast("Το Place ID και το Universe ID πρέπει να είναι μόνο αριθμοί.")
                return
            args.append(f"roblox-studio:1+launchmode:edit+task:EditPlace+placeId:{pid}+universeId:{uid}")
        self.studio, self.player, self.stud = scan()
        if self.studio:
            self.show_state()
            return
        self.apply_if_closed()
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.toast(f"Δεν ξεκίνησε: {e}")
            return
        self.starting = 45  # ticks of two seconds: updates can take a while
        self.show_state()

    def trim(self):
        self.clean.set_sensitive(False)
        before = proc_mb(self.studio)[0] if self.studio else 0

        def done(p, res):
            p.communicate_utf8_finish(res)
            after = proc_mb(self.studio)[0] if self.studio else 0
            self.toast(f"RAM: {gb(before)} → {gb(after)} GB" if p.get_successful() else "Ο καθαρισμός δεν έγινε.")
            self.tick()

        try:
            p = Gio.Subprocess.new([CLI, "free"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            p.communicate_utf8_async(None, None, done)
        except GLib.Error as e:
            self.toast(f"Ο καθαρισμός δεν έγινε: {e.message}")

    def open_path(self, path):
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(self, None, None)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    # ---- live state
    def tick(self):
        was = self.studio
        self.studio, self.player, self.stud = scan()
        if self.studio:
            self.starting = 0
        elif self.starting:
            self.starting -= 1
        if was and not self.studio:
            self.graph.data.clear()
        if not self.studio and not self.stud and not self.starting:
            if self.s.pending:
                self.apply_if_closed()
            elif was:  # Studio may have changed its own settings
                self.s.read_files()
                self.s.save()
                self.refresh_rows()
        ram, swap = proc_mb(self.studio) if self.studio else (0, 0)
        if self.studio:
            self.graph.data.append((ram, swap))
        self.graph.queue_draw()
        self.big.set_label(gb(ram))
        self.zram.set_label(f"{gb(swap)} GB")
        self.free.set_label(f"{gb(available_mb())} GB")
        if self.player:
            self.warn.set_label(f"Το Roblox Player είναι ανοιχτό και πιάνει {gb(proc_mb(self.player)[0])} GB.")
        self.warn.set_visible(bool(self.player))
        self.show_state()
        return True

    def show_state(self):
        name = self.s.v["place_name"] or "Το place μου"
        busy = bool(self.studio or self.starting)
        self.place.set_label(name)
        self.state.set_label("Το Studio είναι ανοιχτό" if self.studio else "Ξεκινάει…" if self.starting else "Το Studio είναι κλειστό")
        (self.state.add_css_class if self.studio else self.state.remove_css_class)("on")
        self.launch.set_label("Ξεκινάει…" if self.starting else "Το Studio είναι ανοιχτό" if self.studio else f"Launch {name}")
        self.launch.set_sensitive(not busy)
        self.home.set_sensitive(not busy)
        self.clean.set_sensitive(bool(self.studio))
        self.note.set_label("Οι αλλαγές θα ισχύσουν όταν κλείσει το Studio ή το Roblox" if self.s.pending else "")


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.openstd.App", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

    def do_command_line(self, cmd):
        self.activate()
        if "--launch" in cmd.get_arguments()[1:]:
            self.win.start(True)
        return 0

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.win = None
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_string(":root { --accent-bg-color: #f5a011; --accent-fg-color: #141c28; --accent-color: #5dcfbe; "
                             "--window-bg-color: #141c28; --card-bg-color: #1c2636; }" + CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)

    def do_activate(self):
        if not self.win:
            self.win = Window(self)
        self.win.present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
