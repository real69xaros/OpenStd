"""Every option OpenStd has, once. The window, the command line and the launch all read this table."""
import json
from dataclasses import dataclass, field

from .paths import SETTINGS, write_atomic

PRODUCTS = ("player", "studio")


@dataclass(frozen=True)
class Option:
    key: str
    group: str
    title: str
    help: str
    player: object                   # default for Roblox; None = Roblox does not have it
    studio: object                   # default for Studio; None = Studio does not have it
    choices: dict = field(default_factory=dict)   # value -> label
    range: tuple = ()                # low, high, step
    live: bool = False               # takes effect without a restart

    def default(self, product):
        return getattr(self, product)

    def valid(self, value, product):
        default = self.default(product)
        if default is None:
            return False
        if self.choices:
            return value in self.choices
        if isinstance(default, bool):
            return isinstance(value, bool)
        if self.range:
            return isinstance(value, int) and not isinstance(value, bool) and self.range[0] <= value <= self.range[1]
        return isinstance(value, type(default))


O = Option
GROUPS = ("Εικόνα", "Shaders", "Γραφικά", "Απόδοση", "Μνήμη", "Παράθυρο", "Για προχωρημένους")
OPTIONS = (
    # picture
    O("gpu", "Εικόνα", "Κάρτα γραφικών", "Βάλε το Studio στη δεύτερη κάρτα για να μείνει όλη η δυνατή στο παιχνίδι",
      "auto", "auto", {"auto": "Αυτόματα (η δυνατή)", "nvidia": "NVIDIA", "intel": "Intel", "amd": "AMD"}),
    O("render_scale", "Εικόνα", "Ανάλυση εικόνας (%)", "Το παιχνίδι ζωγραφίζει σε μικρότερη ανάλυση και η εικόνα μεγαλώνει. Δίνει τα περισσότερα FPS",
      100, 100, range=(25, 100, 5)),
    O("upscaler", "Εικόνα", "Μεγέθυνση εικόνας", "Ισχύει όταν η ανάλυση είναι κάτω από 100%",
      "sgsr-ed", "sgsr-ed", {"sgsr-ed": "SGSR (ελαφρύ)", "ravu-ar": "RAVU (πιο καθαρό)", "none": "Απλή (πιο γρήγορη)"}),
    O("presentation", "Εικόνα", "Συγχρονισμός οθόνης", "Mailbox: πολλά FPS χωρίς σκίσιμο της εικόνας",
      "mailbox", "fifo", {"mailbox": "Mailbox", "immediate": "Χωρίς συγχρονισμό", "fifo": "VSync", "fifo_relaxed": "Adaptive VSync"}),
    O("frame_queue", "Εικόνα", "Καρέ σε αναμονή", "Με λίγα, τα FPS κολλάνε σε πολλαπλάσιο των Hz της οθόνης. 0 = αυτόματα", 0, None, range=(0, 8, 1)),
    O("direct_present", "Εικόνα", "Άμεση παρουσίαση", "Κάθε καρέ πάει στην οθόνη χωρίς ενδιάμεσο αντίγραφο. Ξεκουράζει την κάρτα. Κλείσ' το αν η κάμερα δεν κινείται ομαλά",
      False, None),
    O("fps_cap", "Εικόνα", "Όριο FPS", "0 = χωρίς όριο. Στο Studio ισχύει όταν το κοιτάς", 0, 120, range=(0, 1000, 10)),
    O("frame_generation", "Εικόνα", "Παραγωγή καρέ (OpenFG)", "Βάζει ενδιάμεσα καρέ. Δείχνει πιο ομαλό, αλλά τρώει κάρτα και τα πραγματικά FPS πέφτουν",
      0, None, {0: "Κλειστή", 2: "2x", 3: "3x", 4: "4x"}),
    # shaders: drawn by the runtime over the finished frame, never inside Roblox
    O("shader", "Shaders", "Εμφάνιση", "Εφέ πάνω στην έτοιμη εικόνα. Αλλάζει αμέσως, ακόμα και την ώρα που παίζεις",
      "off", None, {"off": "Κλειστά", "realistic": "Ρεαλιστικό", "cinematic": "Κινηματογραφικό", "vivid": "Ζωντανά χρώματα",
                    "sunset": "Ηλιοβασίλεμα", "clean": "Μόνο πιο καθαρή εικόνα"}, live=True),
    O("shader_strength", "Shaders", "Ένταση (%)", "100 = κανονική. Αλλάζει αμέσως", 100, None, range=(10, 150, 10), live=True),
    # graphics: only flags on Roblox's own allowlist
    O("quality", "Γραφικά", "Ποιότητα γραφικών", "1 = πιο γρήγορα, 21 = πιο όμορφα, 0 = αποφασίζει το Roblox", 0, 1, range=(0, 21, 1)),
    O("textures", "Γραφικά", "Ποιότητα υφών", "Χαμηλότερα = λιγότερη μνήμη κάρτας", -1, 1,
      {-1: "Αυτόματα", 0: "Πολύ χαμηλή", 1: "Χαμηλή", 2: "Μεσαία", 3: "Υψηλή"}),
    O("mesh", "Γραφικά", "Λεπτομέρεια μοντέλων", "-1 = αποφασίζει το Roblox, 0 = απλά μοντέλα από κοντά", -1, -1, range=(-1, 9, 1)),
    O("msaa", "Γραφικά", "Εξομάλυνση (MSAA)", "Λιγότερο = πιο γρήγορα", 0, 1, {0: "Αυτόματα", 1: "Κλειστή", 2: "2x", 4: "4x", 8: "8x"}),
    O("grass", "Γραφικά", "Γρασίδι", "Γρασίδι πάνω στο terrain", True, False),
    O("sky", "Γραφικά", "Ουρανός", "Κλειστό: απλός γκρι ουρανός", True, False),
    O("lighting", "Γραφικά", "Ζωντανός φωτισμός", "Κλειστό: ο φωτισμός δεν ανανεώνεται", True, True),
    O("dpi_quality", "Γραφικά", "Ίδια ποιότητα σε μεγέθυνση οθόνης", "Κρατά την ποιότητα όταν η οθόνη έχει scale", False, False),
    # performance
    O("background_fps", "Απόδοση", "FPS στο παρασκήνιο", "Ισχύει όποτε κάνεις κλικ σε άλλο παράθυρο, ακόμα κι αν βλέπεις το παιχνίδι σε δεύτερη οθόνη. 0 = χωρίς όριο",
      120, 5, range=(0, 240, 1)),
    O("cpu_weight", "Απόδοση", "Προτεραιότητα επεξεργαστή", "Ποιος κερδίζει όταν τρέχουν μαζί. 100 = κανονική", 400, 60, range=(1, 1000, 10)),
    O("main_core", "Απόδοση", "Πυρήνας για το κύριο thread", "Κρατά έναν γρήγορο πυρήνα μόνο για το παιχνίδι",
      "auto", "off", {"auto": "Αυτόματα", "1": "Πάντα", "off": "Όχι"}),
    O("memory_scout", "Απόδοση", "Πρόβλεψη μνήμης", "Φέρνει από πριν δεδομένα στον πυρήνα του παιχνιδιού (Intel)", True, False),
    O("recorder_thread", "Απόδοση", "Ξεχωριστό thread γραφικών", "Γράφει τις εντολές της κάρτας σε δικό του thread", True, True),
    O("fast_mix", "Απόδοση", "Γρήγορα shaders", "Λίγο λιγότερη ακρίβεια στα χρώματα για πιο γρήγορα shaders", True, True),
    O("fast_wait", "Απόδοση", "Γρήγορη αναμονή threads", "Τα threads περιμένουν ξύπνια. Σε laptop με κοινό ρεύμα για επεξεργαστή και κάρτα μπορεί να ρίξει τα FPS", False, False),
    O("gamemode", "Απόδοση", "GameMode", "Ζητά από το σύστημα μέγιστη απόδοση", True, False),
    # memory
    O("trim", "Μνήμη", "Αυτόματος καθαρισμός RAM", "Συμπιέζει μνήμη που δεν χρησιμοποιείται. Περιμένει όσο παίζεις, εκτός αν τελειώνει η RAM", False, True, live=True),
    O("trim_mb", "Μνήμη", "Όριο RAM (MB)", "Ο καθαρισμός ξεκινά πάνω από αυτό", 4000, 2500, range=(1500, 12000, 250), live=True),
    O("fast_free", "Μνήμη", "Άμεση επιστροφή μνήμης", "Δίνει πίσω τη μνήμη μόλις ελευθερωθεί", False, True),
    O("huge_pages", "Μνήμη", "Μεγάλες σελίδες μνήμης", "Πιάνει περισσότερη RAM και μπορεί να φέρει μικρά κολλήματα", False, False),
    O("script_analysis", "Μνήμη", "Script Analysis", "Δείχνει λάθη στον κώδικα. Σε places με χιλιάδες scripts τρώει πολλά GB", None, False),
    # window
    O("small_window", "Παράθυρο", "Μικρό παράθυρο", "Ανοίγει στα 816x640. Τα λιγότερα pixel δίνουν πολλά FPS. Μόνο σε KDE", False, None),
    O("titlebar", "Παράθυρο", "Μπάρα τίτλου", "Ποιος σχεδιάζει την μπάρα του παραθύρου",
      "native", "native", {"native": "Του συστήματος", "macos": "macOS με μενού", "macos-plain": "macOS χωρίς μενού"}),
    O("backend", "Παράθυρο", "Σύστημα παραθύρων", "X11 μόνο αν το Wayland έχει πρόβλημα", "wayland", "wayland", {"wayland": "Wayland", "x11": "X11"}),
    O("command_key", "Παράθυρο", "Πλήκτρο Command", "Ποιο πλήκτρο κάνει τις συντομεύσεις", "edit", "ctrl",
      {"edit": "Ctrl μόνο για αντιγραφή/επικόλληση", "ctrl": "Ctrl παντού", "super": "Super", "alt": "Alt"}),
    O("key_map", "Παράθυρο", "Αλλαγή πλήκτρων", "Μορφή 8:9,mouse4:44 (κωδικοί SDL)", "", None),
    # advanced
    O("mangohud", "Για προχωρημένους", "MangoHud", "FPS και φορτίο πάνω στην εικόνα", False, False),
    O("flags", "Για προχωρημένους", "Extra FastFlags (JSON)", "Μόνο όσα επιτρέπει το Roblox. Τα άλλα αγνοούνται", "", ""),
    O("wrapper", "Για προχωρημένους", "Εντολή πριν από το Roblox", "Π.χ. gamescope -f --", "", ""),
    O("environment", "Για προχωρημένους", "Μεταβλητές περιβάλλοντος", "ΟΝΟΜΑ=τιμή, χωρισμένες με κενό", "", ""),
)
BY_KEY = {o.key: o for o in OPTIONS}

# What each look asks the runtime's shader for. Exposure 1 and everything else 0 is the picture as it was.
LOOKS = {
    "realistic": dict(exposure=1.03, bloom=0.22, threshold=0.80, contrast=0.25, clarity=0.35, sharpen=0.55, saturation=0.10, warmth=0.06, split_tone=0.15, vignette=0.10),
    "cinematic": dict(exposure=0.95, bloom=0.28, threshold=0.75, contrast=0.40, clarity=0.30, sharpen=0.35, saturation=-0.05, warmth=0.08, split_tone=0.55, vignette=0.35),
    "vivid": dict(exposure=1.03, bloom=0.18, threshold=0.80, contrast=0.25, clarity=0.30, sharpen=0.55, saturation=0.40),
    "sunset": dict(exposure=0.95, bloom=0.30, threshold=0.72, contrast=0.25, clarity=0.25, sharpen=0.35, saturation=0.15, warmth=0.75, split_tone=0.35, vignette=0.20),
    "clean": dict(sharpen=0.85),
}

PRESETS = {
    "Μέγιστα FPS": {
        "player": dict(shader="off", render_scale=50, upscaler="sgsr-ed", presentation="mailbox", direct_present=True, frame_queue=8, fps_cap=0, frame_generation=0, quality=1, textures=0,
                       mesh=0, msaa=1, grass=False, sky=False, lighting=True, background_fps=0, main_core="1", huge_pages=False, gamemode=True),
        "studio": dict(quality=1, textures=1, mesh=-1, msaa=1, grass=False, sky=False, background_fps=5, presentation="fifo", trim=True, trim_mb=2000),
    },
    "Ισορροπία": {
        "player": dict(shader="off", render_scale=70, upscaler="sgsr-ed", presentation="mailbox", direct_present=False, frame_queue=0, fps_cap=0, frame_generation=0, quality=4, textures=1,
                       mesh=-1, msaa=1, grass=False, sky=True, lighting=True, background_fps=120, main_core="auto", huge_pages=False, gamemode=True),
        "studio": dict(quality=3, textures=1, mesh=-1, msaa=1, grass=False, sky=True, background_fps=10, presentation="fifo", trim=True, trim_mb=2500),
    },
    "Ποιότητα": {
        "player": dict(shader="off", render_scale=100, presentation="mailbox", direct_present=False, frame_queue=0, fps_cap=0, frame_generation=0, quality=0, textures=-1,
                       mesh=-1, msaa=0, grass=True, sky=True, lighting=True, background_fps=120, main_core="auto", huge_pages=False, gamemode=True),
        "studio": dict(quality=0, textures=-1, mesh=-1, msaa=0, grass=True, sky=True, background_fps=30, presentation="fifo", trim=True, trim_mb=4000),
    },
    "Ultra Realistic": {   # the best picture Roblox has, on a pipeline that wastes no frames
        "player": dict(render_scale=100, presentation="mailbox", direct_present=True, frame_queue=8, fps_cap=0, frame_generation=0, quality=21,
                       textures=3, mesh=9, msaa=4, grass=True, sky=True, lighting=True, shader="realistic", shader_strength=100, small_window=False, background_fps=0, main_core="1",
                       huge_pages=False, gamemode=True),
        "studio": dict(render_scale=100, quality=21, textures=3, mesh=9, msaa=4, grass=True, sky=True, lighting=True, background_fps=5,
                       presentation="fifo", trim=True, trim_mb=4000),
    },
}

RECORD = "Ρεκόρ FPS"
# What a place can use instead of the usual Roblox settings. The record is only for places which are about the number.
PLACE_PROFILES = {**{name: p["player"] for name, p in PRESETS.items()}, RECORD: {
    **PRESETS["Μέγιστα FPS"]["player"], "background_fps": 0, "frame_queue": 8, "direct_present": False,
    "render_scale": 25, "upscaler": "none", "small_window": True, "fast_wait": False}}


def clean_places(raw):
    out = []
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict):
            continue
        place = {k: str(p.get(k, "")).strip() for k in ("name", "place_id", "universe_id")}
        if str(p.get("profile")) in PLACE_PROFILES:
            place["profile"] = p["profile"]
        if place["place_id"].isdigit() and len(place["place_id"]) <= 20 and (not place["universe_id"] or place["universe_id"].isdigit()):
            place["name"] = place["name"][:60] or place["place_id"]
            out.append(place)
    return out


class Settings:
    def __init__(self, path=SETTINGS):
        self.path = path
        self.load()

    def load(self):
        try:
            raw = json.loads(self.path.read_text())
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):
            raw = {}
            try:   # keep an unreadable file for the user instead of writing over it
                self.path.replace(self.path.with_suffix(".broken.json"))
            except OSError:
                pass
        self.take(raw)

    def take(self, raw):
        raw = raw if isinstance(raw, dict) else {}
        self.values = {}
        for product in PRODUCTS:
            saved = raw.get(product) if isinstance(raw.get(product), dict) else {}
            self.values[product] = {
                o.key: saved[o.key] if o.key in saved and o.valid(saved[o.key], product) else o.default(product)
                for o in OPTIONS if o.default(product) is not None}
        self.places = clean_places(raw.get("places"))
        self.keep_history = raw.get("keep_history") is True

    def dump(self):
        return {**self.values, "places": self.places, "keep_history": self.keep_history}

    def save(self):
        write_atomic(self.path, json.dumps(self.dump(), ensure_ascii=False, indent=2) + "\n")

    def get(self, product, key):
        return self.values[product][key]

    def set(self, product, key, value):
        if key not in BY_KEY or not BY_KEY[key].valid(value, product):
            raise ValueError(f"{product}.{key}: {value!r}")
        self.values[product][key] = value

    def for_place(self, place_id):
        """The profile this place has of its own, laid over the Roblox settings. Nothing is saved."""
        name = next((p.get("profile") for p in self.places if p["place_id"] == place_id), None)
        for key, value in PLACE_PROFILES.get(name, {}).items():
            self.set("player", key, value)
        return name

    def preset(self, name):
        for product, values in PRESETS[name].items():
            for key, value in values.items():
                self.set(product, key, value)
