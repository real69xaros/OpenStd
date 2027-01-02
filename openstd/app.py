"""The OpenStd window."""
import json
import os
import re
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

import gi

os.environ.setdefault("GSK_RENDERER", "cairo")   # a small still window: no need to keep the graphics card awake
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_foreign("cairo")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import __version__, engine, paths  # noqa: E402
from .settings import GROUPS, OPTIONS, PLACE_PROFILES, PRESETS, PRODUCTS, Settings, clean_places  # noqa: E402

CSS = """
:root { --accent-bg-color: #f5a011; --accent-fg-color: #141c28; --accent-color: #5dcfbe;
        --window-bg-color: #141c28; --view-bg-color: #141c28; --card-bg-color: #1c2636; }
window { background: #141c28; color: #e8edf4; }
headerbar { background: transparent; box-shadow: none; }
.side { background: #1c2636; border-right: 1px solid #2d3a4f; padding: 0 12px 16px 12px; }
.brand { font-size: 20px; font-weight: 800; }
.muted { color: #a3b1c4; }
.nav { background: transparent; }
.nav row { border-radius: 10px; padding: 10px 12px; margin: 2px 0; font-weight: 600; }
.nav row:selected { background: #2a3649; color: #ffffff; }
.panel { background: #1c2636; border-radius: 14px; padding: 22px; }
.name { font-size: 26px; font-weight: 800; }
.state { font-weight: 600; color: #a3b1c4; }
.state.on { color: #5dcfbe; }
.big { font-size: 44px; font-weight: 300; font-feature-settings: "tnum"; }
.num { font-weight: 700; font-feature-settings: "tnum"; }
.launch { background: #f5a011; color: #141c28; font-size: 16px; font-weight: 700; padding: 13px; border-radius: 10px; }
.launch:hover { background: #fab94f; }
.launch:active { background: #e08520; }
.launch:disabled { background: #2a3649; color: #a3b1c4; opacity: 1; filter: none; }
.plain { background: #2a3649; color: #e8edf4; padding: 9px 14px; border-radius: 10px; font-weight: 600; }
.plain:hover { background: #35445b; }
.plain:disabled { color: #8fa0b6; opacity: 1; filter: none; }
button:focus-visible, row:focus-visible { outline: 2px solid #5dcfbe; outline-offset: 2px; }
.note { background: #3a2f1c; color: #fbcf83; padding: 10px 14px; border-radius: 10px; }
"""
NAMES = {p: engine.PRODUCTS[p]["name"] for p in PRODUCTS}


def gb(mb):
    return f"{mb / 1024:.1f}".replace(".", ",")


def label(text="", *css, **kw):
    return Gtk.Label(label=text, xalign=0, css_classes=list(css), **kw)


def button(text, css, clicked):
    b = Gtk.Button(label=text, css_classes=[css])
    b.connect("clicked", lambda *_: clicked())
    return b


class Graph(Gtk.DrawingArea):
    """Memory over the last five minutes: in RAM, and compressed on top."""

    def __init__(self):
        super().__init__(content_height=70, hexpand=True)
        self.data = deque(maxlen=150)
        self.set_draw_func(self.draw)

    def draw(self, _a, cr, w, h):
        cr.set_source_rgb(0.176, 0.227, 0.31)
        cr.set_line_width(1)
        for y in (0.5, h // 2 + 0.5, h - 0.5):
            cr.move_to(0, y)
            cr.line_to(w, y)
        cr.stroke()
        if len(self.data) < 2:
            return
        top = max(2048, max(a + b for a, b in self.data) * 1.1)
        step = w / (self.data.maxlen - 1)
        x0 = w - step * (len(self.data) - 1)
        for pick, rgb in ((sum, (0.11, 0.50, 0.47)), (lambda p: p[0], (0.96, 0.63, 0.067))):
            cr.set_source_rgb(*rgb)
            cr.move_to(x0, h)
            for i, p in enumerate(self.data):
                cr.line_to(x0 + i * step, h - h * pick(p) / top)
            cr.line_to(w, h)
            cr.close_path()
            cr.fill()


class Card(Gtk.Box):
    """One program: its state, frame rate, memory and launch button."""

    def __init__(self, win, product):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["panel"], hexpand=True)
        self.win, self.product, self.child, self.text = win, product, None, ""
        self.before = []   # what was open when the last launch started
        self.append(label(NAMES[product], "name"))
        self.state = label("", "state", ellipsize=3)
        self.append(self.state)
        line = Gtk.Box(spacing=28, margin_top=6)
        self.numbers = {}
        for key, unit in (("ram", "GB RAM"), ("fps", "FPS"), ("vram", "GB κάρτας")):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.numbers[key] = label("–", "big")
            box.append(self.numbers[key])
            box.append(label(unit, "muted"))
            line.append(box)
        self.append(line)
        self.graph = Graph()
        self.append(self.graph)
        self.launch = button("", "launch", self.start)
        self.append(self.launch)
        row = Gtk.Box(spacing=8, homogeneous=True)
        self.free = button("Καθάρισε RAM", "plain", self.clean)
        row.append(self.free)
        row.append(button("Ρυθμίσεις", "plain", lambda: win.go(product)))
        self.append(row)

    def start(self, link=""):
        self.before = engine.running_all().get(self.product, [])
        if self.child or self.before and self.product not in engine.MANY:
            self.win.toast(f"Το {NAMES[self.product]} {'ξεκινάει ήδη' if self.child else 'είναι ήδη ανοιχτό'}.")
            return
        env = {**{k: v for k, v in os.environ.items() if k != "GSK_RENDERER"}, "PYTHONPATH": str(Path(__file__).parent.parent), "PYTHONUNBUFFERED": "1"}
        try:   # a process of its own: closing this window does not close Roblox
            self.child = subprocess.Popen([sys.executable, "-m", "openstd", self.product, *([link] if link else [])], env=env,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          text=True, start_new_session=True)
        except OSError as e:
            self.win.toast(f"Δεν ξεκίνησε: {e}")
            return
        self.text = "Ξεκινάει…"
        threading.Thread(target=self.follow, args=(self.child,), daemon=True).start()
        self.win.tick()

    def follow(self, child):
        last = ""
        for line in child.stdout:
            last = line.strip() or last
            GLib.idle_add(self.say, last)
        GLib.idle_add(self.ended, child, child.wait(), last)

    def say(self, text):
        if engine.running(self.product) and not text.startswith("Ξεκινάω"):
            self.win.toast(text)
        self.text = text
        self.win.tick()

    def ended(self, child, code, last):
        if self.child is child:
            self.child = None
        if code:
            self.win.toast(last or "Κάτι πήγε στραβά. Δες τα logs.")
        self.win.tick()

    def clean(self):
        def work():
            try:
                before, after = engine.free_now(self.product)
                text = f"RAM: {gb(before)} → {gb(after)} GB"
            except engine.Problem as e:
                text = str(e)
            GLib.idle_add(self.win.toast, text)
        threading.Thread(target=work, daemon=True).start()

    def tick(self, pids):
        pid, many = bool(pids), self.product in engine.MANY
        if many and set(pids) - set(self.before):   # the last launch is up, so another may start
            self.child = None
        _, ram, zram = engine.memory_of(pids)
        h = engine.health(self.product) if pid else None
        if pid:
            self.graph.data.append((ram, zram))
        else:
            self.graph.data.clear()
        self.graph.queue_draw()
        self.numbers["ram"].set_label(gb(ram) if pid else "–")
        self.numbers["fps"].set_label(str(h["fps"]) if h else "–")
        self.numbers["vram"].set_label(str(h["vram"]).replace(".", ",") if h and h["vram"] else "–")
        self.state.set_label((f"{len(pids)} ανοιχτά" if len(pids) > 1 else "Ανοιχτό") + (f", {gb(zram)} GB συμπιεσμένα" if zram > 100 else "") if pid else self.text if self.child else "Κλειστό")
        (self.state.add_css_class if pid else self.state.remove_css_class)("on")
        self.launch.set_label("Είναι ανοιχτό" if pid and not many else "Ξεκινάει…" if self.child
                              else f"Άνοιξε {'κι άλλο ' if pid else ''}{NAMES[self.product]}")
        self.launch.set_sensitive(not self.child and (many or not pid))
        self.free.set_sensitive(bool(pid))


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="OpenStd", default_width=1080, default_height=740)
        self.set_size_request(900, 600)
        self.s, self.loading, self.rows, self.squeezed = Settings(), False, {}, 0
        self.toasts = Adw.ToastOverlay()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120, hexpand=True, vexpand=True)
        self.pages = [("home", "Αρχική", self.build_home()), ("player", "Roblox", self.build_options("player")),
                      ("studio", "Studio", self.build_options("studio")), ("places", "Places", self.build_places()),
                      ("tools", "Εργαλεία", self.build_tools())]
        for key, _, page in self.pages:
            self.stack.add_named(page, key)
        body = Gtk.Box()
        body.append(self.build_side())
        right = Adw.ToolbarView(hexpand=True)
        self.note = label("", "muted")
        right.add_top_bar(Adw.HeaderBar(title_widget=self.note, show_start_title_buttons=False))
        right.set_content(self.stack)
        body.append(right)
        self.toasts.set_child(body)
        self.set_content(self.toasts)
        self.refresh()
        self.seen = self.stamp()
        self.tick()
        GLib.timeout_add_seconds(2, self.tick)

    def stamp(self):
        try:
            return self.s.path.stat().st_mtime_ns
        except OSError:
            return None

    def save(self):
        self.s.save()
        engine.write_look(self.s)
        self.seen = self.stamp()

    def reload(self):
        """Take in changes made elsewhere, such as `openstd preset`, so this window never saves old values over them."""
        if self.stamp() != self.seen:
            self.s.load()
            self.refresh()
            self.seen = self.stamp()

    def build_side(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["side"], width_request=200)
        side.append(Adw.HeaderBar(show_end_title_buttons=False, title_widget=Gtk.Label()))
        brand = Gtk.Box(spacing=10, margin_bottom=16, margin_start=6)
        logo = Gtk.Image.new_from_file(str(paths.DATA / "logo.png"))
        logo.set_pixel_size(40)
        brand.append(logo)
        brand.append(label("OpenStd", "brand"))
        side.append(brand)
        self.nav = Gtk.ListBox(css_classes=["nav"], selection_mode=Gtk.SelectionMode.BROWSE)
        for _, title, _ in self.pages:
            self.nav.append(Gtk.ListBoxRow(child=label(title)))
        self.nav.connect("row-selected", lambda _l, r: r and self.stack.set_visible_child_name(self.pages[r.get_index()][0]))
        side.append(self.nav)
        side.append(Gtk.Box(vexpand=True))
        side.append(label(f"Έκδοση {__version__}", "muted", margin_start=8))
        self.nav.select_row(self.nav.get_row_at_index(0))
        return side

    def go(self, key):
        self.nav.select_row(self.nav.get_row_at_index([k for k, _, _ in self.pages].index(key)))

    # ---- home
    def build_home(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=24, margin_end=24, margin_bottom=24)
        self.warn = label("", "note", wrap=True, visible=False)
        box.append(self.warn)
        cards = Gtk.Box(spacing=16, homogeneous=True)
        self.cards = {p: Card(self, p) for p in PRODUCTS}
        for c in self.cards.values():
            cards.append(c)
        box.append(cards)
        box.append(label("Προφίλ", "num", margin_top=8))
        row = Gtk.Box(spacing=8, homogeneous=True)
        for name in PRESETS:
            row.append(button(name, "plain", lambda n=name: self.preset(n)))
        box.append(row)
        box.append(label("Τα places σου", "num", margin_top=8))
        self.quick = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(self.quick)
        return Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def fill_quick(self):
        while child := self.quick.get_first_child():
            self.quick.remove(child)
        if not self.s.places:
            self.quick.append(button("Πρόσθεσε ένα place", "plain", lambda: self.go("places")))
        for p in self.s.places:
            row = Gtk.Box(spacing=8)
            row.append(label(p["name"], hexpand=True, ellipsize=3))
            row.append(button("Παίξε", "plain", lambda p=p: self.open_place("player", p)))
            row.append(button("Άνοιξε στο Studio", "plain", lambda p=p: self.open_place("studio", p)))
            self.quick.append(row)

    def open_place(self, product, p):
        if product == "studio" and not p["universe_id"]:
            self.toast("Βάλε και το Universe ID για να ανοίγει στο Studio.")
            return
        self.go("home")
        self.cards[product].start(engine.link_for(product, p["place_id"], p["universe_id"]))

    # ---- settings, straight from the table
    def build_options(self, product):
        page = Adw.PreferencesPage()
        for name in GROUPS:
            group = Adw.PreferencesGroup(title=name)
            found = False
            for o in OPTIONS:
                if o.group == name and o.default(product) is not None:
                    group.add(self.build_row(product, o))
                    found = True
            if found:
                page.add(group)
        return page

    def build_row(self, product, o):
        default = o.default(product)
        if o.choices:
            keys = list(o.choices)
            row = Adw.ComboRow(title=o.title, subtitle=o.help, model=Gtk.StringList.new(list(o.choices.values())))
            prop, to, back = "selected", lambda i: keys[i], keys.index
        elif isinstance(default, bool):
            row, prop, to, back = Adw.SwitchRow(title=o.title, subtitle=o.help), "active", bool, bool
        elif o.range:
            row = Adw.SpinRow.new_with_range(*o.range)
            row.set_title(o.title)
            row.set_subtitle(o.help)
            prop, to, back = "value", int, float
        else:
            row = Adw.EntryRow(title=f"{o.title} – {o.help}", show_apply_button=True)
            prop, to, back = "text", str, str
        self.rows[product, o.key] = (row, prop, back)

        def changed(*_):
            if self.loading:
                return
            value = to(row.get_property(prop))
            if o.key == "flags" and value.strip():
                try:
                    bad = [k for k in json.loads(value) if k not in engine.ALLOWED_FLAGS]
                except (ValueError, TypeError):
                    self.toast("Το JSON δεν είναι σωστό και δεν το έσωσα.")
                    return
                if bad:
                    self.toast(f"Το Roblox δεν επιτρέπει: {', '.join(bad[:3])}")
            self.s.set(product, o.key, value)
            self.save()
            self.tick()
        row.connect("apply" if isinstance(row, Adw.EntryRow) else f"notify::{prop}", changed)
        return row

    def refresh(self):
        self.loading = True
        for (product, key), (row, prop, back) in self.rows.items():
            row.set_property(prop, back(self.s.get(product, key)))
        self.loading = False
        self.fill_quick()
        self.fill_places()

    def preset(self, name):
        self.s.preset(name)
        self.save()
        self.refresh()
        self.toast(f"Προφίλ: {name}. Ισχύει από το επόμενο άνοιγμα.")

    # ---- places
    def build_places(self):
        page = Adw.PreferencesPage()
        add = Adw.PreferencesGroup(title="Νέο place", description="Τα IDs είναι στο Creator Dashboard, στις τρεις τελείες του place.")
        self.new = {}
        for key, title in (("name", "Όνομα"), ("place_id", "Place ID"), ("universe_id", "Universe ID (μόνο για το Studio)")):
            self.new[key] = Adw.EntryRow(title=title)
            add.add(self.new[key])
        add.add(Gtk.Box(margin_top=8))
        add.add(button("Πρόσθεσε", "launch", self.add_place))
        page.add(add)
        self.places = Adw.PreferencesGroup(title="Τα places σου")
        self.place_rows = []
        page.add(self.places)
        return page

    def add_place(self):
        place = clean_places([{k: r.get_text() for k, r in self.new.items()}])
        if not place:
            self.toast("Το Place ID πρέπει να είναι μόνο αριθμοί.")
            return
        self.s.places += place
        self.save()
        for r in self.new.values():
            r.set_text("")
        self.refresh()

    def fill_places(self):
        for r in self.place_rows:
            self.places.remove(r)
        self.place_rows = []
        for p in self.s.places:
            row = Adw.ActionRow(title=GLib.markup_escape_text(p["name"]), subtitle=p["place_id"])
            names = [None, *PLACE_PROFILES]
            pick = Gtk.DropDown(model=Gtk.StringList.new(["Κανονικές ρυθμίσεις", *PLACE_PROFILES]), valign=Gtk.Align.CENTER,
                                selected=names.index(p.get("profile")), tooltip_text="Ρυθμίσεις μόνο για αυτό το place")
            pick.connect("notify::selected", lambda d, _s, p=p, names=names: self.place_profile(p, names[d.get_selected()]))
            row.add_suffix(pick)
            for icon, tip, fn in (("list-add-symbolic", "Συντόμευση στο μενού εφαρμογών", self.shortcut), ("user-trash-symbolic", "Αφαίρεση", self.remove_place)):
                b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER, css_classes=["flat"])
                b.connect("clicked", lambda _b, p=p, fn=fn: fn(p))
                row.add_suffix(b)
            self.places.add(row)
            self.place_rows.append(row)
        self.places.set_visible(bool(self.place_rows))

    def place_profile(self, p, name):
        p.pop("profile", None)
        if name:
            p["profile"] = name
        self.save()

    def remove_place(self, p):
        self.s.places.remove(p)
        self.save()
        self.refresh()

    def shortcut(self, p):
        name = re.sub(r"[\x00-\x1f\\]", " ", p["name"])
        paths.write_atomic(paths.HOME / f".local/share/applications/openstd-place-{p['place_id']}.desktop",
                           f"[Desktop Entry]\nType=Application\nName={name}\nExec={paths.HOME}/.local/bin/openstd player {p['place_id']}\n"
                           "Icon=openstd\nCategories=Game;\n", 0o644)
        self.toast(f"Το «{p['name']}» μπήκε στο μενού εφαρμογών.")

    # ---- tools
    def build_tools(self):
        page = Adw.PreferencesPage()

        def group(title, *rows):
            g = Adw.PreferencesGroup(title=title)
            for name, sub, fn in rows:
                row = Adw.ActionRow(title=name, subtitle=sub, activatable=True)
                row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
                row.connect("activated", lambda _r, fn=fn: fn())
                g.add(row)
            page.add(g)
            return g

        group("Από το Stud", ("Φέρε ρυθμίσεις και plugins του Studio", "Το login δεν αντιγράφεται: θα συνδεθείς μία φορά εδώ", self.import_stud))
        group("Σύνδεσμοι", ("Άνοιγε το Roblox με το OpenStd", "Για το κουμπί Play στο site και τα αρχεία .rbxl", self.make_default))
        group("Ρυθμίσεις", ("Εξαγωγή", "Σώσε όλες τις ρυθμίσεις σε αρχείο", self.export), ("Εισαγωγή", "Φέρε ρυθμίσεις από αρχείο", self.import_file))
        group("Φάκελοι", ("Logs", "Χρήσιμα αν κάτι κρασάρει", lambda: self.open_path(paths.LOGS)), ("Αρχεία του OpenStd", "Runtime, Roblox και Studio", lambda: self.open_path(paths.DATA)))
        g = Adw.PreferencesGroup(title="Ιστορικό")
        row = Adw.SwitchRow(title="Κράτα ποια places άνοιξα", subtitle="Μένει μόνο σε αυτόν τον υπολογιστή")
        row.set_active(self.s.keep_history)
        row.connect("notify::active", lambda r, _p: self.set_history(r.get_active()))
        g.add(row)
        page.add(g)
        return page

    def set_history(self, on):
        self.s.keep_history = on
        self.save()
        if not on:
            paths.HISTORY.unlink(missing_ok=True)

    def import_stud(self):
        def work():
            try:
                text = f"Αντιγράφηκαν {engine.import_stud(lambda _t: None)} αρχεία."
            except (engine.Problem, OSError) as e:
                text = str(e)
            GLib.idle_add(self.toast, text)
        self.toast("Αντιγράφω…")
        threading.Thread(target=work, daemon=True).start()

    def make_default(self):
        kinds = ["x-scheme-handler/roblox", "x-scheme-handler/roblox-player", "x-scheme-handler/roblox-studio", "x-scheme-handler/roblox-studio-auth",
                 "application/x-roblox-rbxl", "application/x-roblox-rbxlx"]
        done = subprocess.run(["xdg-mime", "default", "openstd.desktop", *kinds], capture_output=True)
        self.toast("Το OpenStd ανοίγει πλέον τους συνδέσμους του Roblox." if not done.returncode else "Το σύστημα δεν το επέτρεψε.")

    def export(self):
        def done(dialog, result):
            try:
                f = dialog.save_finish(result)
            except GLib.Error:
                return
            Path(f.get_path()).write_text(json.dumps(self.s.dump(), ensure_ascii=False, indent=2))
            self.toast("Οι ρυθμίσεις σώθηκαν.")
        Gtk.FileDialog(initial_name="openstd-settings.json").save(self, None, done)

    def import_file(self):
        def done(dialog, result):
            try:
                raw = json.loads(Path(dialog.open_finish(result).get_path()).read_text())
            except GLib.Error:
                return
            except (OSError, ValueError):
                self.toast("Το αρχείο δεν διαβάζεται.")
                return
            for p in PRODUCTS:   # these run programs, so they never arrive from someone else's file
                for key in ("wrapper", "environment"):
                    if isinstance(raw, dict) and isinstance(raw.get(p), dict):
                        raw[p][key] = self.s.get(p, key)
            self.s.take(raw)
            self.save()
            self.refresh()
            self.toast("Οι ρυθμίσεις μπήκαν. Η εντολή και οι μεταβλητές έμειναν οι δικές σου.")
        Gtk.FileDialog().open(self, None, done)

    def open_path(self, path):
        path.mkdir(parents=True, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(self, None, None)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    def tick(self):
        self.reload()
        open_now = engine.running_all()
        for p, c in self.cards.items():
            c.tick(open_now.get(p, []))
        both = len(open_now) == len(PRODUCTS)
        v = self.s.values["studio"]
        slow = both and (v["background_fps"] == 0 or v["background_fps"] > 15)
        player = self.s.values["player"]
        h = engine.health("player") if "player" in open_now and not player["fps_cap"] else None
        self.squeezed = self.squeezed + 1 if h and h["fps"] > 30 and engine.slow_link(player["gpu"]) else 0
        stuck = self.squeezed > 10   # twenty seconds: a card that only rested has sped up by then
        self.warn.set_label("Η σύνδεση της κάρτας γραφικών έχει κολλήσει στην πιο αργή ταχύτητα (PCIe 1) και ρίχνει πολύ τα FPS. Κάνε επανεκκίνηση τον υπολογιστή."
                            if stuck else "Τρέχουν μαζί, και το Studio τρώει κάρτα στο παρασκήνιο. Βάλε «FPS στο παρασκήνιο» στο 5 για περισσότερα FPS στο παιχνίδι.")
        self.warn.set_visible(stuck or slow)
        self.note.set_label("Οι ρυθμίσεις ισχύουν από το επόμενο άνοιγμα" if open_now else "")
        return True


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.openstd.App")
        self.win = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)

    def do_activate(self):
        if not self.win:
            self.win = Window(self)
        self.win.present()
