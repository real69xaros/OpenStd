"""Where OpenStd keeps its files. Nothing here depends on another launcher."""
import os
from pathlib import Path

HOME = Path.home()


def _xdg(name, default):
    value = os.environ.get(name, "")
    return Path(value) if value.startswith("/") else HOME / default


DATA = _xdg("XDG_DATA_HOME", ".local/share") / "openstd"
CONFIG = _xdg("XDG_CONFIG_HOME", ".config") / "openstd"
STATE = _xdg("XDG_STATE_HOME", ".local/state") / "openstd"
CACHE = _xdg("XDG_CACHE_HOME", ".cache") / "openstd"
RUN = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/openstd-{os.getuid()}") / "openstd"

RUNTIME = DATA / "runtime"
ROSEMARY = RUNTIME / "rosemary"
OPENFG = RUNTIME / "openfg"
PREFIX = DATA / "prefix"
APPS = DATA / "apps"
LOGS = STATE / "logs"
SETTINGS = CONFIG / "settings.json"
LOOK = STATE / "look"
HISTORY = STATE / "history.json"


def write_atomic(path, data, mode=0o600):
    """Replace a file in one step, so a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        mode = path.stat().st_mode & 0o777
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data.encode() if isinstance(data, str) else data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
