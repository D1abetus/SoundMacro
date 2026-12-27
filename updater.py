"""Installs new versions of SoundMacro.

An update is a zip in the "update" folder, named SoundMacro-*.zip, that holds a new "soundmacro"
folder (and maybe README.txt). The "data" folder with sounds and macros is never touched. The
version before stays in "soundmacro.old", and is put back if the new one does not start.
"""

import glob
import json
import os
import re
import shutil
import time
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
_VERSION = re.compile(r'__version__ = "(\d+(?:\.\d+)*)"')


def _key(version):
    return tuple(int(n) for n in version.split("."))


def _path(base, *names):
    return os.path.join(base, *names)


def log(text, base=BASE):
    os.makedirs(_path(base, "data"), exist_ok=True)
    with open(_path(base, "data", "update_log.txt"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + text + "\n")


def installed(base=BASE):
    with open(_path(base, "soundmacro", "__init__.py"), encoding="utf-8") as f:
        return _VERSION.search(f.read()).group(1)


def _failed(base):
    """Versions that did not start. They are not tried again."""
    try:
        with open(_path(base, "update", "failed.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def pending(base=BASE):
    """(version, zip path) of the newest update that is newer than this version, or None."""
    best = None
    for path in glob.glob(_path(glob.escape(base), "update", "SoundMacro-*.zip")):
        try:
            with zipfile.ZipFile(path) as z:
                version = _VERSION.search(z.read("soundmacro/__init__.py").decode("utf-8")).group(1)
        except (OSError, KeyError, ValueError, AttributeError, zipfile.BadZipFile):
            continue                    # not an update, or still being copied
        if version not in _failed(base) and (best is None or _key(version) > _key(best[0])):
            best = (version, path)
    return best if best and _key(best[0]) > _key(installed(base)) else None


def recover(base=BASE):
    """Puts the old version back if an install was cut off halfway."""
    if not os.path.isdir(_path(base, "soundmacro")) and os.path.isdir(_path(base, "soundmacro.old")):
        os.rename(_path(base, "soundmacro.old"), _path(base, "soundmacro"))


def install(base=BASE):
    """Installs the pending update, if any. Returns its version, or None."""
    found = pending(base)
    if not found:
        return None
    version, path = found
    now, new, old = (_path(base, "soundmacro" + end) for end in ("", ".new", ".old"))
    shutil.rmtree(new, ignore_errors=True)
    readme = None
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            parts = info.filename.split("/")
            if info.is_dir() or ".." in parts or "\\" in info.filename or ":" in info.filename:
                continue
            if parts[0] == "soundmacro":
                target = _path(new, *parts[1:])
                data = z.read(info)     # also checks that the file is not damaged
                if target.endswith(".py"):
                    compile(data, target, "exec")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as f:
                    f.write(data)
            elif parts == ["README.txt"]:
                readme = z.read(info)
    shutil.rmtree(old, ignore_errors=True)
    os.rename(now, old)
    try:
        os.rename(new, now)
    except OSError:
        os.rename(old, now)
        raise
    if readme:
        with open(_path(base, "README.txt"), "wb") as f:
            f.write(readme)
    os.remove(path)
    log(f"Updated to {version}.", base)
    return version


def rollback(base=BASE):
    """Puts the previous version back. Returns True if there was one."""
    now, old = _path(base, "soundmacro"), _path(base, "soundmacro.old")
    if not os.path.isdir(old):
        return False
    bad = installed(base)
    os.makedirs(_path(base, "update"), exist_ok=True)
    with open(_path(base, "update", "failed.json"), "w", encoding="utf-8") as f:
        json.dump(_failed(base) + [bad], f)
    shutil.rmtree(now + ".bad", ignore_errors=True)
    os.rename(now, now + ".bad")
    os.rename(old, now)
    shutil.rmtree(now + ".bad", ignore_errors=True)
    log(f"Version {bad} did not start, so {installed(base)} was put back.", base)
    return True
