"""Starts SoundMacro: installs a waiting update first, then runs the app."""

import os
import subprocess
import sys
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import updater  # noqa: E402


def only_instance():
    """False if SoundMacro is already open. Two copies would both answer to F8."""
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    only_instance.handle = k32.CreateMutexW(None, 0, "Local\\SoundMacro-app")
    return ctypes.get_last_error() != 183           # ERROR_ALREADY_EXISTS


def restart(args=()):
    """Starts the app again. The new process waits until this one has ended."""
    program = [sys.executable] if os.path.basename(sys.executable).lower() == "soundmacro.exe" \
        else [sys.executable, os.path.abspath(__file__)]
    subprocess.Popen(program + ["--after", str(os.getpid()), *args], cwd=BASE)


def wait_for_exit(pid):
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle = k32.OpenProcess(0x00100000, 0, pid)    # SYNCHRONIZE
        if handle:
            k32.WaitForSingleObject(handle, 10000)


def main():
    args = sys.argv[1:]
    if args[:1] == ["--after"]:
        wait_for_exit(int(args[1]))
        args = args[2:]
    if not only_instance():
        from soundmacro.winaudio import show_running_app
        show_running_app()
        return
    updater.recover()
    updated = None
    try:
        updated = updater.install()
    except Exception as e:  # noqa: BLE001 - the version that works is still there
        updater.log(f"The update could not be installed: {e!r}")
    try:
        from soundmacro.app import main as run
        again = run(args, updated)
    except Exception:  # noqa: BLE001
        updater.log(traceback.format_exc())
        if updated and updater.rollback():
            restart()
            return
        import tkinter
        from tkinter import messagebox
        tkinter.Tk().withdraw()
        messagebox.showerror("SoundMacro could not start", traceback.format_exc()[-1500:])
        return
    if again is not None:
        restart(again)


if __name__ == "__main__":
    main()
