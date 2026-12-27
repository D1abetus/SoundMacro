"""Downloads new versions from the project's GitHub releases into the "update" folder, where
updater.py finds them. Uses Windows' own HTTPS (WinINet), which follows the PC's proxy settings and
keeps the package small: the bundled Python has no ssl module."""

import ctypes
import hashlib
import json
import os
import re

import updater

LATEST = "https://api.github.com/repos/D1abetus/SoundMacro/releases/latest"
FILES = "https://github.com/D1abetus/SoundMacro/releases/download/"
MAX_SIZE = 50_000_000


def fetch(url):
    """The contents of an https address. Raises OSError if it can't be read."""
    net = ctypes.WinDLL("wininet", use_last_error=True)
    ptr, u32 = ctypes.c_void_p, ctypes.c_uint32
    net.InternetOpenW.restype = net.InternetOpenUrlW.restype = ptr
    net.InternetOpenW.argtypes = [ctypes.c_wchar_p, u32, ctypes.c_wchar_p, ctypes.c_wchar_p, u32]
    net.InternetOpenUrlW.argtypes = [ptr, ctypes.c_wchar_p, ctypes.c_wchar_p, u32, u32, ptr]
    net.InternetReadFile.argtypes = [ptr, ptr, u32, ptr]
    net.HttpQueryInfoW.argtypes = [ptr, u32, ptr, ptr, ptr]
    net.InternetCloseHandle.argtypes = [ptr]

    def check(ok):
        if not ok:
            raise OSError(f"Windows network error {ctypes.get_last_error()}")
        return ok
    session = check(net.InternetOpenW("SoundMacro", 0, None, None, 0))
    try:
        # RELOAD | NO_CACHE_WRITE | SECURE | NO_COOKIES | NO_UI
        page = check(net.InternetOpenUrlW(session, url, None, 0, 0x80000000 | 0x04000000 | 0x00800000
                                          | 0x00080000 | 0x00000200, None))
        try:
            status, size = u32(), u32(4)
            check(net.HttpQueryInfoW(page, 19 | 0x20000000, ctypes.byref(status), ctypes.byref(size), None))
            if status.value != 200:
                raise OSError(f"HTTP status {status.value}")
            data, buf, got = bytearray(), ctypes.create_string_buffer(65536), u32()
            while True:
                check(net.InternetReadFile(page, buf, len(buf), ctypes.byref(got)))
                if not got.value:
                    return bytes(data)
                data += buf.raw[:got.value]
                if len(data) > MAX_SIZE:
                    raise OSError("the file is too large")
        finally:
            net.InternetCloseHandle(page)
    finally:
        net.InternetCloseHandle(session)


def download(base=updater.BASE, get=fetch):
    """Puts the newest release in the update folder if it is newer than this version.
    Returns its version, or None when there is nothing new."""
    release = json.loads(get(LATEST))
    version = release["tag_name"].removeprefix("v")
    if not re.fullmatch(r"\d+(\.\d+)*", version):
        return None
    waiting = updater.pending(base)
    newest = waiting[0] if waiting else updater.installed(base)
    if updater._key(version) <= updater._key(newest) or version in updater._failed(base):
        return None
    name = f"SoundMacro-update-{version}.zip"
    asset = next((a for a in release["assets"] if a["name"] == name), None)
    if asset is None or not asset["browser_download_url"].startswith(FILES):
        return None                     # still being published
    data = get(asset["browser_download_url"])
    if asset.get("digest") != "sha256:" + hashlib.sha256(data).hexdigest():
        raise OSError(f"{name} was damaged on the way")
    folder = os.path.join(base, "update")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return version
