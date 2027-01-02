"""Installs Roblox, prepares it and runs it on Rosemary."""
import base64
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from . import paths
from .settings import LOOKS, Settings

PRODUCTS = {
    "player": dict(name="Roblox", binary="MacPlayer", zip="RobloxPlayer.zip", app="RobloxPlayer.app", exe="RobloxPlayer",
                   cookies="com.roblox.RobloxPlayer.cookies.tsv", channel="com.roblox.RobloxPlayerChannel.plist"),
    "studio": dict(name="Roblox Studio", binary="MacStudio", zip="RobloxStudioApp.zip", app="RobloxStudio.app", exe="RobloxStudio",
                   cookies="com.Roblox.RobloxStudio.cookies.tsv", channel="com.roblox.RobloxStudioChannel.plist"),
}
VERSION_HOSTS = ("https://clientsettingscdn.roblox.com", "https://clientsettings.roblox.com")
SETUP_HOSTS = ("https://setup.rbxcdn.com", "https://setup-aws.rbxcdn.com", "https://setup-ak.rbxcdn.com")
# Roblox's published allowlist for local flags. Nothing else is ever written.
ALLOWED_FLAGS = frozenset("""
DFFlagDebugPauseVoxelizer DFFlagDisableDPIScale DFFlagTextureQualityOverrideEnabled DFIntCSGLevelOfDetailSwitchingDistance
DFIntCSGLevelOfDetailSwitchingDistanceL12 DFIntCSGLevelOfDetailSwitchingDistanceL23 DFIntCSGLevelOfDetailSwitchingDistanceL34
DFIntDebugFRMQualityLevelOverride DFIntTextureQualityOverride FFlagDebugGraphicsPreferD3D11 FFlagDebugGraphicsPreferOpenGL
FFlagDebugGraphicsPreferVulkan FFlagDebugSkyGray FFlagHandleAltEnterFullscreenManually FIntDebugForceMSAASamples
FIntFRMMaxGrassDistance FIntFRMMinGrassDistance FIntGrassMovementReducedMotionFactor""".split())
MESH_DISTANCES = {"": 2000, "L12": 1500, "L23": 1000, "L34": 500}
KEEP_LOGS = 10
MANY = ("studio",)   # Roblox itself allows several Studios at once, but one game


class Problem(Exception):
    """Something the user has to know; the text is shown as it is."""


# ---- processes
def _product(pid):
    """Which of our programs a process is, if any."""
    try:
        with open(f"/proc/{pid}/comm", "rb") as f:
            if f.read().strip().lower() != b"main":
                return None
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            args = f.read().decode(errors="replace").split("\0")
    except OSError:
        return None
    return next((p for p, v in PRODUCTS.items() if any(a.endswith(f"MacOS/{v['exe']}") for a in args)), None)


def running_all():
    """{product: [process ids, oldest first]} for what is open, whichever launcher started it."""
    found = {}
    for pid in sorted(int(d) for d in os.listdir("/proc") if d.isdigit()):
        if p := _product(pid):
            found.setdefault(p, []).append(pid)
    return found


def running(product):
    """The process id of an open Roblox or Studio, or None."""
    return next(iter(running_all().get(product, [])), None)


def _parent(pid):
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def started_by(product, launcher):
    """The open program that came from this launch, when there may be others of the same kind."""
    for pid in running_all().get(product, []):
        up = pid
        while up > 1 and up != launcher:
            up = _parent(up)
        if up == launcher:
            return pid
    return None


def memory(pid):
    """(anonymous MB in RAM, all MB in RAM, MB compressed)"""
    out = {}
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                k, _, v = line.partition(":")
                if k in ("RssAnon", "VmRSS", "VmSwap"):
                    out[k] = int(v.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return out.get("RssAnon", 0), out.get("VmRSS", 0), out.get("VmSwap", 0)


def memory_of(pids):
    return tuple(map(sum, zip((0, 0, 0), *map(memory, pids))))


# ---- the macOS environment and Roblox itself
def runtime_ready():
    return os.access(paths.ROSEMARY, os.X_OK)


def rosemary(*args, env=None):
    base = {k: v for k, v in os.environ.items() if not k.startswith("ROSEMARY_")}
    base.update({"ROSEMARY_PREFIX_SETUP": "download", **(env or {})})
    return subprocess.run([str(paths.ROSEMARY), *args], env=base, stdin=subprocess.DEVNULL, capture_output=True, text=True)


def ensure_prefix(say):
    if not runtime_ready():
        raise Problem("Λείπει το runtime. Τρέξε ξανά το install.sh.")
    if (paths.PREFIX / "root").is_dir():
        rosemary("prefix", "update", str(paths.PREFIX))  # a failure keeps the working base
        return
    say("Ετοιμάζω το περιβάλλον macOS…")
    paths.PREFIX.parent.mkdir(parents=True, exist_ok=True)
    done = rosemary("prefix", "create", str(paths.PREFIX))
    if done.returncode or not (paths.PREFIX / "root").is_dir():
        raise Problem("Δεν δημιουργήθηκε το περιβάλλον macOS: " + (done.stderr.strip().splitlines() or ["άγνωστο λάθος"])[-1])


def library():
    """~/Library inside the prefix, once a first run has made it."""
    found = [Path(p) for p in glob.glob(str(paths.PREFIX / "root/Users/*/Library")) if "/Shared/" not in p]
    return next((p for p in found if p.parent.name == os.environ.get("USER")), found[0] if found else None)


def fetch(url, timeout=15):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "OpenStd"}), timeout=timeout)


def assigned_channel(product):
    lib = library()
    try:
        text = (lib / "Preferences" / PRODUCTS[product]["channel"]).read_text(errors="replace") if lib else ""
    except OSError:
        return ""
    m = re.search(r"<key>www\.roblox\.com</key>\s*<string>\s*([A-Za-z0-9_-]+)\s*</string>", text)
    return m[1] if m and m[1].lower() != "production" else ""


def served(product):
    """(build, version) Roblox serves to this account now; None when offline."""
    channel = assigned_channel(product)
    for host in VERSION_HOSTS:
        url = f"{host}/v2/client-version/{PRODUCTS[product]['binary']}" + (f"/channel/{channel}" if channel else "")
        try:
            with fetch(url) as r:
                data = json.load(r)
        except (OSError, ValueError):
            continue
        build = str(data.get("clientVersionUpload", ""))
        if re.fullmatch(r"version-[0-9a-fA-F]+", build):
            return build, str(data.get("version", "")), channel
    return None


def app_dir(product, build):
    return paths.APPS / product / build / PRODUCTS[product]["app"]


def installed(product):
    try:
        build, version = (paths.APPS / product / "current").read_text().split()[:2]
    except (OSError, ValueError):
        return None
    return (build, version) if app_dir(product, build).is_dir() else None


def manifest(app):
    """Hashes of the code Roblox shipped, without the one settings file we write beside it."""
    out = {}
    contents = app / "Contents"
    for root in (contents / "MacOS", contents / "_CodeSignature"):
        for f in sorted(root.rglob("*")):
            rel = f.relative_to(app).as_posix()
            if "/ClientSettings/" in rel or f.is_dir() and not f.is_symlink():
                continue
            if f.is_symlink():
                out[rel] = hashlib.sha256(os.readlink(f).encode()).hexdigest()
            else:
                with open(f, "rb") as src:
                    out[rel] = hashlib.file_digest(src, "sha256").hexdigest()
    return out


def unpack(archive, into):
    """Unpack with permissions and links, refusing anything that points outside."""
    links = []
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            rel = PurePosixPath(info.filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise Problem("Το αρχείο του Roblox έχει λάθος διαδρομές και δεν το άνοιξα.")
            target, mode = into / rel, info.external_attr >> 16
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif stat.S_ISLNK(mode):
                links.append((target, z.read(info).decode()))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                target.chmod(0o755 if mode & 0o111 else 0o644)
    root = into.resolve()
    for target, to in links:   # last, so nothing is ever written through a link
        if to.startswith("/") or not (target.parent / to).resolve().is_relative_to(root):
            raise Problem("Το αρχείο του Roblox έχει λάθος συνδέσμους και δεν το άνοιξα.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(to)


def is_intact(product, build):
    try:
        return json.loads((paths.APPS / product / build / "manifest.json").read_text()) == manifest(app_dir(product, build))
    except (OSError, ValueError):
        return False


def update(product, say):
    """Install or update from Roblox's own servers. Returns the app folder."""
    p, have = PRODUCTS[product], installed(product)
    home = paths.APPS / product
    say(f"Ελέγχω για νέα έκδοση του {p['name']}…")
    with ThreadPoolExecutor(1) as side:   # the files are checked while Roblox's server answers
        asked = side.submit(served, product)
        intact = bool(have) and is_intact(product, have[0])
        now = asked.result()
    if have and intact and (now is None or now[0] == have[0]):
        return app_dir(product, have[0])
    if now is None:
        raise Problem("Δεν απαντά το Roblox, οπότε δεν μπορώ να το κατεβάσω. Έλεγξε το ίντερνετ.")
    build, version, channel = now
    home.mkdir(parents=True, exist_ok=True)
    for junk in (*home.glob("*.zip"), *home.glob("*.partial")):
        shutil.rmtree(junk) if junk.is_dir() else junk.unlink()
    archive, staging = home / f"{build}.zip", home / f"{build}.partial"
    for host in SETUP_HOSTS:
        url = f"{host}/{'channel/common/' if channel else ''}mac/{build}-{p['zip']}"
        try:
            with fetch(url, 30) as r, open(archive, "wb") as out:
                total, got, shown = int(r.headers.get("Content-Length") or 0), 0, -1
                while chunk := r.read(1 << 20):
                    out.write(chunk)
                    got += len(chunk)
                    pct = got * 100 // total if total else 0
                    if pct != shown:
                        shown = pct
                        say(f"Κατεβάζω {p['name']} {version}: {pct}%")
            if total and got != total:
                continue
            break
        except OSError:
            continue
    else:
        archive.unlink(missing_ok=True)
        if have and intact:
            return app_dir(product, have[0])
        raise Problem(f"Δεν κατέβηκε το {p['name']}. Δοκίμασε ξανά.")
    say(f"Ανοίγω {p['name']} {version}…")
    try:
        unpack(archive, staging)
        if not (staging / p["app"] / "Contents/MacOS" / p["exe"]).is_file():
            raise Problem(f"Το {p['name']} που κατέβηκε δεν είναι ολόκληρο.")
        (staging / "manifest.json").write_text(json.dumps(manifest(staging / p["app"])))
    except (OSError, zipfile.BadZipFile, Problem) as e:
        shutil.rmtree(staging, ignore_errors=True)
        raise e if isinstance(e, Problem) else Problem(f"Δεν άνοιξε το αρχείο του {p['name']}: {e}")
    finally:
        archive.unlink(missing_ok=True)
    if (home / build).exists():
        shutil.rmtree(home / build)
    staging.rename(home / build)
    paths.write_atomic(home / "current", f"{build} {version}\n", 0o644)
    for old in home.glob("version-*"):
        if old.name != build and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    return app_dir(product, build)


# ---- what Roblox reads: flags and its own settings
def flags(s, product):
    v, out = s.values[product], {}
    try:
        extra = json.loads(v["flags"]) if v["flags"].strip() else {}
    except ValueError:
        extra = {}
    out.update(extra if isinstance(extra, dict) else {})
    if v["quality"]:
        out["DFIntDebugFRMQualityLevelOverride"] = v["quality"]
    if v["textures"] >= 0:
        out.update(DFFlagTextureQualityOverrideEnabled=True, DFIntTextureQualityOverride=v["textures"])
    if v["mesh"] >= 0:
        out.update({f"DFIntCSGLevelOfDetailSwitchingDistance{k}": d * v["mesh"] // 9 for k, d in MESH_DISTANCES.items()})
    if v["msaa"]:
        out["FIntDebugForceMSAASamples"] = v["msaa"]
    if not v["grass"]:
        out.update(FIntFRMMinGrassDistance=0, FIntFRMMaxGrassDistance=0, FIntGrassMovementReducedMotionFactor=0)
    if not v["sky"]:
        out["FFlagDebugSkyGray"] = True
    if not v["lighting"]:
        out["DFFlagDebugPauseVoxelizer"] = True
    if v["dpi_quality"]:
        out["DFFlagDisableDPIScale"] = True
    return {k: str(x) for k, x in out.items() if k in ALLOWED_FLAGS}


def set_xml(path, tag, name, value):
    text = path.read_text()
    new = re.sub(rf'(<{tag} name="{re.escape(name)}">)[^<]*(</{tag}>)', lambda m: m[1] + value + m[2], text)
    if new != text:
        paths.write_atomic(path, new)


def write_roblox_settings(s, product, app):
    folder = app / "Contents/MacOS/ClientSettings"
    paths.write_atomic(folder / "ClientAppSettings.json", json.dumps(flags(s, product), indent=2), 0o644)
    lib = library()
    if not lib:
        return
    if product == "player":
        for f in (lib / "Roblox").glob("GlobalBasicSettings_*.xml"):
            if not f.stem.endswith("_Studio"):
                set_xml(f, "int", "FramerateCap", str(s.get("player", "fps_cap") or 9999))
    else:
        for f in (lib / "Roblox").glob("GlobalSettings_*.xml"):
            set_xml(f, "bool", "Enable Script Analysis", "true" if s.get("studio", "script_analysis") else "false")


# ---- hardware
def cpu_list(text):
    out = []
    for part in text.strip().split(","):
        if part:
            a, _, b = part.partition("-")
            out += range(int(a), int(b or a) + 1)
    return out


def slow_cpus():
    """The efficient cores of an Intel hybrid processor."""
    try:
        return ",".join(map(str, cpu_list(Path("/sys/devices/cpu_atom/cpus").read_text())))
    except (OSError, ValueError):
        return ""


VENDORS = {"0x10de": "nvidia", "0x8086": "intel", "0x1002": "amd"}


def pick_card(wanted, present):
    return wanted if wanted in present else next((g for g in ("nvidia", "amd", "intel") if g in present), None)


def slow_link(wanted="auto", root="/sys/class/drm"):
    """Whether the card in use talks to the computer at the slowest PCIe speed though it can do far better.
    Normal while it rests. Under load it is stuck, and every frame for a laptop's own screen has to squeeze through."""
    cards = {}
    for f in sorted(glob.glob(f"{root}/card[0-9]/device/vendor")):
        try:
            cards.setdefault(VENDORS.get(Path(f).read_text().strip()), Path(f).parent)
        except OSError:
            pass
    card = cards.get(pick_card(wanted, cards))
    try:
        now, best = (float((card / f"{k}_link_speed").read_text().split()[0]) for k in ("current", "max"))
    except (TypeError, OSError, ValueError, IndexError):
        return False
    return now <= 2.5 and best >= 8


def gpu_drivers():
    """vendor -> Vulkan driver file, for the cards that are really here"""
    files = {"nvidia": ("nvidia_icd*.json",), "intel": ("intel_icd*.json",), "amd": ("radeon_icd*.json", "amd_icd64.json")}
    out = {}
    for f in glob.glob("/sys/class/drm/card[0-9]/device/vendor"):
        name = VENDORS.get(Path(f).read_text().strip())
        for root in ("/usr/share/vulkan/icd.d", "/etc/vulkan/icd.d"):
            for pattern in files.get(name, ()):
                for hit in sorted(glob.glob(f"{root}/{pattern}")):
                    if "i686" not in hit:
                        out.setdefault(name, hit)
    return out


# ---- the launch
CODE_LOADERS = {"VK_LAYER_PATH", "VK_ADD_LAYER_PATH", "VK_IMPLICIT_LAYER_PATH", "VK_ADD_IMPLICIT_LAYER_PATH", "VK_INSTANCE_LAYERS",
                "VK_LOADER_LAYERS_ENABLE", "VK_ICD_FILENAMES", "VK_DRIVER_FILES", "VK_ADD_DRIVER_FILES", "SDL_DYNAMIC_API"}


def look_text(values):
    """The chosen look as the runtime reads it; empty when shaders are off."""
    k = values.get("shader_strength", 100) / 100
    look = LOOKS.get(values.get("shader"), {})
    scaled = {"exposure": lambda v: 1 + (v - 1) * k, "threshold": lambda v: v}
    return "".join(f"{name}={scaled.get(name, lambda v: v * k)(v):.3f}\n" for name, v in look.items())


def write_look(s):
    """Hand the chosen shaders to the runtime, which reads the file again when it changes."""
    text = look_text(s.values["player"])
    try:
        if paths.LOOK.read_text() == text:
            return
    except OSError:
        pass
    paths.write_atomic(paths.LOOK, text)


def environment(s, product):
    v = s.values[product]
    env = {k: x for k, x in os.environ.items()
           if not k.startswith(("ROSEMARY_", "OPENFG_", "LD_", "DYLD_")) and k not in CODE_LOADERS}
    env.update(
        ROSEMARY_PREFIX=str(paths.PREFIX), ROSEMARY_PREFIX_SETUP="download", ROSEMARY_PROC_TRANSLATED="0",
        ROSEMARY_REFUSED_PROGRAMS="RobloxPlayerInstaller:RobloxStudioInstaller", ROSEMARY_HEALTH_LOG="1", ROSEMARY_HEALTH_EVERY="5", ROSEMARY_STATUS_ITEMS="0",
        ROSEMARY_SHADER_CACHE=str(paths.CACHE / "shaders"), ROSEMARY_ROOTFS_CACHE=str(paths.CACHE / "rootfs"),
        ROSEMARY_WINDOW_STATE=str(paths.STATE / (f"window-{product}" + ("-small" if v.get("small_window") else ""))),
        ROSEMARY_DECORATIONS="server" if v["titlebar"] == "native" else "client",
        ROSEMARY_MENU="titlebar" if v["titlebar"] == "macos" else "none",
        ROSEMARY_METAL_PRESENTATION_MODE=v["presentation"],
        ROSEMARY_METAL_RECORDER_THREAD="1" if v["recorder_thread"] else "0",
        SDL_APP_ID=f"local.openstd.{product}", SDL_APP_NAME="OpenStd", WEBKIT_FORCE_COMPOSITING_MODE="1",
        __GL_SHADER_DISK_CACHE_SKIP_CLEANUP="1")
    icon = paths.DATA / "logo.png"
    if icon.exists():
        env["ROSEMARY_WINDOW_ICON"] = str(icon)
    if env.get("WAYLAND_DISPLAY"):
        env["SDL_VIDEO_DRIVER"] = "x11" if v["backend"] == "x11" and env.get("DISPLAY") else "wayland"

    drivers = gpu_drivers()
    card = pick_card(v["gpu"], drivers)
    if card:
        env["VK_DRIVER_FILES"] = drivers[card]
        if card == "nvidia":
            env.update(__NV_PRIME_RENDER_OFFLOAD="1", __GLX_VENDOR_LIBRARY_NAME="nvidia", __VK_LAYER_NV_optimus="NVIDIA_only")

    if v["render_scale"] < 100:
        env.update(ROSEMARY_RENDER_SCALE=str(v["render_scale"] / 100), ROSEMARY_UPSCALER=v["upscaler"])
    if product == "player":   # named even when off, so a look can be turned on during a game
        write_look(s)
        env["ROSEMARY_LOOK_FILE"] = str(paths.LOOK)
    queue, direct = v.get("frame_queue", 0), v.get("direct_present", False)
    if queue:
        env["ROSEMARY_SWAPCHAIN_IMAGES"] = str(queue)
    if direct:
        env["ROSEMARY_DIRECT_PRESENT"] = "1"
    if queue or direct:   # a frame shown directly is held until the next one, so Roblox gets one more to draw into
        env["ROSEMARY_METAL_DRAWABLES"] = str(max(4 if direct else 3, queue // 2))
    if v["presentation"] in ("mailbox", "immediate"):
        env["ROSEMARY_SCREEN_REFRESH_RATE"] = "9999"   # told the screen's own rate, Roblox never goes above it
    if product == "studio" and v["fps_cap"]:
        env["ROSEMARY_SCREEN_REFRESH_RATE"] = str(v["fps_cap"])   # Studio has no frame rate setting of its own
    if v["background_fps"]:
        env["ROSEMARY_BACKGROUND_FPS"] = str(v["background_fps"])
    if v["fast_mix"]:
        env["ROSEMARY_METAL_MAP_MIX_TO_FMIX"] = "1"
    if v["fast_wait"]:
        env["ROSEMARY_ULOCK_SPINS"] = "10000"
    if v["huge_pages"]:
        env["ROSEMARY_HUGE_PAGES"] = "1"
    if v["main_core"] != "off":
        env["ROSEMARY_MAIN_THREAD_CORE"] = v["main_core"]
        env["ROSEMARY_MAIN_THREAD_CORE_RESULT"] = str(paths.STATE / f"main-core-{product}")
        if v["memory_scout"]:
            env["ROSEMARY_MEMORY_SCOUT"] = "1"
        if slow_cpus():
            env["ROSEMARY_SPARE_CPUS"] = slow_cpus()
    if v["fast_free"]:
        env.update(MIMALLOC_PURGE_DELAY="0", MIMALLOC_ABANDONED_PAGE_PURGE="1", MIMALLOC_PAGE_FULL_RETAIN="0")

    if v["command_key"] == "edit":
        env.update(ROSEMARY_CONTROL_EDIT_KEYS="1", ROSEMARY_PLAIN_CTRL_CLICK="1")
    else:
        env["ROSEMARY_COMMAND_KEY"] = v["command_key"]
    if v.get("key_map"):
        env["ROSEMARY_KEY_MAP"] = v["key_map"]
    if v["mangohud"]:
        env.update(MANGOHUD="1", ROSEMARY_SWAPCHAIN_MAIN_WINDOW_ONLY="1")
        env["MANGOHUD_CONFIG"] = env.get("MANGOHUD_CONFIG", "read_cfg") + ",picmip=-17"
    if v.get("frame_generation") and (paths.OPENFG / "layer.json").exists():
        env.update(VK_ADD_LAYER_PATH=str(paths.OPENFG), VK_INSTANCE_LAYERS="VK_LAYER_OPENSTD_openfg", OPENFG_ENABLE="1",
                   OPENFG_CONFIG=str(paths.OPENFG / "conf.toml"), OPENFG_MULTIPLIER=str(v["frame_generation"]),
                   OPENFG_PERFORMANCE_MODE="1", DISABLE_OPENFG="1")
    for item in v["environment"].split():
        name, eq, value = item.partition("=")
        if eq and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            env[name] = value
    return env


def link_for(product, place=None, universe=None):
    if not place:
        return ""
    if product == "player":
        return f"roblox://experiences/start?placeId={place}"
    return f"roblox-studio:1+launchmode:edit+task:EditPlace+placeId:{place}+universeId:{universe or 0}"


def place_of(link):
    found = re.search(r"placeId=(\d+)", urllib.parse.unquote(link), re.I)
    return found[1] if found else None


def product_of(link):
    if link.startswith(("roblox-studio:", "roblox-studio-auth:")) or link.lower().endswith((".rbxl", ".rbxlx")):
        return "studio"
    if link.startswith(("roblox:", "roblox-player:")):
        return "player"
    raise Problem("Αυτός ο σύνδεσμος δεν είναι του Roblox.")


# ---- the sign-in: in the system keyring while Roblox is closed
def _keyring():
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    schema = Secret.Schema.new("local.openstd.Login", Secret.SchemaFlags.NONE, {"product": Secret.SchemaAttributeType.STRING})
    return Secret, schema


def _cookie_file(product):
    lib = library()
    return lib / "Cookies" / PRODUCTS[product]["cookies"] if lib else None


def unlock_login(product):
    f = _cookie_file(product)
    if not f or f.exists():
        return
    try:
        Secret, schema = _keyring()
        saved = Secret.password_lookup_sync(schema, {"product": product}, None)
        if saved:
            paths.write_atomic(f, base64.b64decode(saved), 0o600)
    except Exception as e:   # no keyring: Roblox simply asks for the sign-in
        print(f"openstd: keyring: {type(e).__name__}")


def lock_login(product):
    f = _cookie_file(product)
    if not f or not f.exists():
        return
    try:
        Secret, schema = _keyring()
        data = base64.b64encode(f.read_bytes()).decode()
        if Secret.password_store_sync(schema, {"product": product}, Secret.COLLECTION_DEFAULT, "OpenStd: Roblox login", data, None) \
                and Secret.password_lookup_sync(schema, {"product": product}, None) == data:
            f.unlink()   # only once the keyring really has it
    except Exception as e:
        f.chmod(0o600)
        print(f"openstd: keyring: {type(e).__name__}")


# ---- memory
class Trimmer:
    """Asks the kernel to compress memory a program is not using, and backs off if it wants it back."""
    STEP_MB, REFAULT_MB, PAUSE, MIN_SWAP_MB = 256, 60, 90, 3000

    def __init__(self, pid):
        self.group = Path("/sys/fs/cgroup" + Path(f"/proc/{pid}/cgroup").read_text().strip().split("::", 1)[1])
        self.pid, self.last, self.wait_until = pid, self.refaults(), 0

    def refaults(self):
        try:
            for line in (self.group / "memory.stat").read_text().splitlines():
                if line.startswith("workingset_refault_anon "):
                    return int(line.split()[1]) * 4 // 1024
        except (OSError, ValueError):
            pass
        return 0

    def reclaim(self, mb):
        for arg in ("swappiness=max", "swappiness=200", ""):   # older kernels know fewer options
            try:
                (self.group / "memory.reclaim").write_text(f"{mb}M {arg}".strip())
                return True
            except OSError as e:
                if e.errno == 11:   # freed less than asked, which is fine
                    return True
                if e.errno != 22:
                    return False
        return False

    def step(self, target_mb):
        now = self.refaults()
        read_back, self.last = now - self.last, now
        if read_back > self.REFAULT_MB:
            self.wait_until = time.monotonic() + self.PAUSE
        if time.monotonic() < self.wait_until or swap_free() < self.MIN_SWAP_MB:
            return
        over = memory(self.pid)[0] - target_mb
        if over > 32:
            self.reclaim(min(over, self.STEP_MB))


def may_trim(product, low_mb=2000):
    """Compressing Studio's memory keeps the processor busy, so while a game runs it waits until memory is short."""
    if product == "player" or not running("player"):
        return True
    found = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
    return bool(found) and int(found[1]) // 1024 < low_mb


def swap_free():
    with open("/proc/meminfo") as f:
        return next((int(line.split()[1]) // 1024 for line in f if line.startswith("SwapFree:")), 0)


def free_now(product):
    pids = running_all().get(product)
    if not pids:
        raise Problem(f"Το {PRODUCTS[product]['name']} δεν είναι ανοιχτό.")
    before = memory_of(pids)[1]
    if not all([Trimmer(pid).reclaim(1500) for pid in pids]):
        raise Problem("Ο πυρήνας δεν επιτρέπει τον καθαρισμό.")
    return before, memory_of(pids)[1]


# ---- history, only if the user turned it on
def remember(log):
    try:
        old = json.loads(paths.HISTORY.read_text())
    except (OSError, ValueError):
        old = []
    text = Path(log).read_text(errors="replace")
    seen = [{"place_id": m[1], "at": int(time.time())} for m in re.finditer(r"! Joining game '[^']*' place (\d+) at", text)]
    paths.write_atomic(paths.HISTORY, json.dumps((seen[::-1] + old)[:50]))


HEALTH = re.compile(r"health: (\d+) fps, slowest second (\d+), longest pause (\d+) ms; main thread (\d+)% busy.*?"
                    r"process (\d+)%[^\n]*?(?:video memory ([\d.]+) of ([\d.]+) GB|; \d+ mouse)")


def health(product):
    """What Roblox last reported about itself, every five seconds. With several open, the one drawing most: the one in use."""
    now = time.time()
    seen = [h for f in paths.LOGS.glob(f"{product}-*.log") if now - f.stat().st_mtime <= 30 and (h := _health(f))]
    if not seen:
        return None
    return {**max(seen, key=lambda h: h["fps"]), "vram": round(sum(h["vram"] for h in seen), 1)}


def _health(log):
    hits = []
    for tail in (32_000, 400_000):   # the last line is nearly always close to the end
        with open(log, "rb") as f:
            f.seek(max(0, os.path.getsize(log) - tail))
            if hits := HEALTH.findall(f.read().decode(errors="replace")):
                break
    if not hits:
        return None
    fps, low, pause, main, cpu, used, budget = hits[-1]
    return dict(fps=int(fps), low=int(low), pause=int(pause), main=int(main), cpu=int(cpu), vram=float(used or 0), budget=float(budget or 0))


SHRINK = """for (const w of workspace.windowList()) if (w.pid === %d && w.normalWindow) {
  const area = w.output.geometry; w.setMaximize(false, false);
  w.frameGeometry = {x: area.x + Math.max(0, (area.width - 816) / 2), y: area.y + Math.max(0, (area.height - 640) / 2), width: 816, height: 640}; }"""


def shrink_window(product, log):
    """Roblox opens at the size of the screen whatever it is asked, so KDE is told to make its window small, once."""
    for _ in range(60):
        time.sleep(1)
        pid = running(product)
        if pid and re.search(r"health: window \d+: \d{3,}x\d{3,}", log.read_text(errors="replace")):
            break
    else:
        return
    time.sleep(3)
    script = paths.RUN / "shrink.js"
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        script.write_text(SHRINK % pid)
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)

        def call(path, face, method, args=None):
            return bus.call_sync("org.kde.KWin", path, "org.kde.kwin." + face, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 5000)
        number = call("/Scripting", "Scripting", "loadScript", GLib.Variant("(ss)", (str(script), "openstd-shrink"))).unpack()[0]
        call(f"/Scripting/Script{number}", "Script", "run")
        time.sleep(1)
        call("/Scripting", "Scripting", "unloadScript", GLib.Variant("(s)", ("openstd-shrink",)))
    except Exception as e:   # another desktop, or none that listens: the window keeps its size
        print(f"Το παράθυρο έμεινε όπως είναι: {e}")


class JoinWatch:
    """Reads the log as it grows, until Roblox has entered the place it was sent to or been refused."""

    def __init__(self, log):
        self.log, self.at, self.text = log, 0, ""

    def look(self):
        """None while undecided, "" once inside, or what to tell the user."""
        with open(self.log, "rb") as f:
            f.seek(self.at)
            new = f.read()
        self.at += len(new)
        self.text = self.text[-4000:] + new.decode(errors="replace")   # a line can arrive in two parts
        if "Game join failed" in self.text:
            refused = "Not authorized to join" in self.text or "join restrictions" in self.text
            return ("Το παιχνίδι δεν δέχεται απευθείας είσοδο σε αυτό το place. Μπες πρώτα στο κύριο place του."
                    if refused else "Το Roblox δεν μπήκε στο place.")
        return "" if "Replicator created" in self.text else None


def claim(product, wait=0, shared=False):
    """The lock a launch holds from its first step until Roblox has closed; None when another one has it.
    Several Studios share it, so whoever gets it alone knows that no other is open."""
    paths.RUN.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock, until = open(paths.RUN / f"{product}.lock", "w"), time.monotonic() + wait
    while True:
        try:
            fcntl.flock(lock, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
            return lock
        except OSError:
            if time.monotonic() >= until:
                lock.close()
                return None
            time.sleep(0.2)


def sweep(product):
    """Stop the helpers Roblox leaves behind, once neither program is open or starting.
    They hold memory, and after an update they would serve the new runtime with the old one."""
    other = claim(next(p for p in PRODUCTS if p != product))
    if not other:
        return
    with other:
        if not running_all() and shutil.which("systemctl"):
            try:
                subprocess.run(["systemctl", "--user", "stop", *(f"openstd-{p}-*.scope" for p in PRODUCTS)],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            except subprocess.TimeoutExpired:
                pass


def enter(product):
    """(start lock, lock, alone). The start lock is released once the program runs, so launches take turns."""
    name = PRODUCTS[product]["name"]
    if product not in MANY:
        if running(product):
            raise Problem(f"Το {name} είναι ήδη ανοιχτό.")
        if not (lock := claim(product, wait=5)):   # the other program may be sweeping up
            raise Problem(f"Το {name} είναι ήδη ανοιχτό ή ξεκινάει.")
        return None, lock, True
    start = claim(f"{product}-start", wait=30)
    if not start:
        raise Problem(f"Ένα άλλο {name} ξεκινάει ακόμα. Δοκίμασε ξανά σε λίγο.")
    if lock := claim(product):
        return start, lock, not running(product)
    if lock := claim(product, wait=8, shared=True):   # one that is closing holds it alone for a moment
        return start, lock, False
    start.close()
    raise Problem(f"Το {name} που είναι ανοιχτό ξεκίνησε με παλιότερο OpenStd. Κλείσ' το και άνοιξέ το ξανά μία φορά.")


def leave(product, lock):
    """Tidy up after a program closed. With several Studios only the last one does, as they share the sign-in."""
    if product in MANY:
        lock.close()
        lock = claim(product)
        if not lock or running(product):
            return
    sweep(product)
    lock_login(product)
    lock.close()


def run(product, link="", say=print):
    """Everything from the click to Roblox closing. Returns its exit code."""
    name = PRODUCTS[product]["name"]
    if link.startswith("roblox-studio-auth:") and running(product) and (have := installed(product)):
        # a sign-in finished in the browser belongs to the Studio that asked; launching the bundle hands it over
        return subprocess.run([str(paths.ROSEMARY), "run", str(app_dir(product, have[0])), link], env=environment(Settings(), product),
                              stdin=subprocess.DEVNULL).returncode
    start, lock, alone = enter(product)
    s = Settings()
    if product == "player" and (profile := s.for_place(place_of(link))):
        say(f"Προφίλ για αυτό το place: {profile}")
    if alone or not (have := installed(product)):
        ensure_prefix(say)
        app = update(product, say)
        write_roblox_settings(s, product, app)
    else:   # the files an open Studio is using stay as they are
        app = app_dir(product, have[0])
    unlock_login(product)
    v = s.values[product]
    for folder in (paths.LOGS, paths.CACHE):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    for old in sorted(paths.LOGS.glob(f"{product}-*.log"))[:-KEEP_LOGS + 1]:
        old.unlink(missing_ok=True)
    log = paths.LOGS / f"{product}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.log"
    cmd = [str(paths.ROSEMARY), "run", str(app / "Contents/MacOS" / PRODUCTS[product]["exe"])] + ([link] if link else [])
    if v["wrapper"].strip():
        import shlex
        cmd = shlex.split(v["wrapper"]) + cmd
    if v["gamemode"] and shutil.which("gamemoderun"):
        cmd = ["gamemoderun", *cmd]
    if shutil.which("systemd-run"):   # a group of its own, for its memory and its share of the processor
        cmd = ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit=openstd-{product}-{os.getpid()}",
               "-p", f"CPUWeight={v['cpu_weight']}", "-p", "TimeoutStopSec=3", "--", *cmd]
    say(f"Ξεκινάω το {name}…")
    child, trimmer = None, None
    join = JoinWatch(log) if product == "player" and link else None

    def stop(*_):
        pid = child and started_by(product, child.pid)
        if pid:
            os.kill(pid, signal.SIGTERM)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        with open(os.open(log, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as out:
            child = subprocess.Popen(cmd, env=environment(s, product), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        if start:
            fcntl.flock(lock, fcntl.LOCK_SH)
            start.close()
        if v.get("small_window"):
            threading.Thread(target=shrink_window, args=(product, log), daemon=True).start()
        while child.poll() is None:
            try:
                child.wait(5 if join else 15)
            except subprocess.TimeoutExpired:
                if join and (answer := join.look()) is not None:
                    join = None
                    if answer:
                        say(answer)
                s.load()
                pid = started_by(product, child.pid)
                if not pid or not s.get(product, "trim"):
                    trimmer = None
                    continue
                if trimmer is None or trimmer.pid != pid:
                    try:
                        trimmer = Trimmer(pid)
                    except (OSError, IndexError):
                        continue
                if may_trim(product):
                    trimmer.step(s.get(product, "trim_mb"))
    finally:
        leave(product, lock)
        if s.keep_history and product == "player":
            remember(log)
    if child.returncode not in (0, -signal.SIGTERM, 128 + signal.SIGTERM):
        raise Problem(f"Το {name} έκλεισε απρόσμενα (κωδικός {child.returncode}). Δες τα logs.")
    return 0


def import_stud(say=print):
    """Bring over Studio's settings and plugins from Stud. Sign-ins are not copied: sign in once here."""
    ensure_prefix(say)
    old = next(iter(glob.glob(str(paths.HOME / ".var/app/io.github.catpieleaf.Stud/data/stud/prefix/root/Users" / os.environ["USER"]))), None)
    if not old:
        raise Problem("Δεν βρήκα ρυθμίσεις του Stud.")
    old, new = Path(old), paths.PREFIX / "root/Users" / os.environ["USER"]
    copied = 0
    for pattern in ("Library/Roblox/GlobalSettings_*.xml", "Library/Roblox/GlobalBasicSettings_*.xml", "Documents/Roblox/Plugins/*"):
        for f in old.glob(pattern):
            to = new / f.relative_to(old)
            if f.is_file() and not to.exists():
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, to)
                copied += 1
    return copied
