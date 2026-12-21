"""What the Innocent Fox icon runs in an installed copy (made by installer/build.py).

The folder holds everything: app/python (the runtime), app/lib/ifox, app/browser, this file.
Profiles and Adorea's data stay in %LOCALAPPDATA%\\InnocentFox, apart from the program.

One copy at a time: started again, it brings the open window to the front.
Updates: after the window opens, a newer version named in latest.json is downloaded and its
SHA-256 checked; when the person closes the window, that installer runs silently. The check goes
straight to GitHub, not through a profile's proxy. No failure here ever stops the browser.
"""
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

APP = Path(__file__).resolve().parent
UPDATE = APP.parent / "update"
VERSION = (APP / "version.txt").read_text(encoding="utf-8").strip()
FIREFOX = APP / "browser" / "firefox" / "firefox.exe"
LATEST = os.environ.get("IFOX_UPDATE_URL",
                        "https://raw.githubusercontent.com/Galaxy-GunPowder/innocent-fox/main/installer/latest.json")
FROM = os.environ.get("IFOX_UPDATE_FROM", "https://github.com/Galaxy-GunPowder/innocent-fox/releases/download/")
MUTEX = "Local\\InnocentFoxApp"             # setup.nsi looks for it before it touches the files

# Before ifox is imported: it reads these once.
HOME = Path(os.environ.get("IFOX_HOME") or Path(os.environ["LOCALAPPDATA"]) / "InnocentFox")
os.environ.update(IFOX_HOME=str(HOME), IFOX_PROFILES=str(HOME / "profiles"), IFOX_BROWSER=str(FIREFOX))

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = (wintypes.HANDLE,)
k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                           ctypes.POINTER(wintypes.DWORD))


def first():
    """True if no other copy runs. The mutex lives as long as this process."""
    k32.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183             # ERROR_ALREADY_EXISTS


def show_open_window():
    """The window that is already open comes to the front."""
    def image(hwnd):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        h = k32.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        k32.CloseHandle(h)
        return buf.value

    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(wintypes.HWND(hwnd), name, 64)
        if (name.value == "MozillaWindowClass" and u32.IsWindowVisible(wintypes.HWND(hwnd))
                and image(hwnd).lower() == str(FIREFOX).lower()):
            found.append(hwnd)
        return True

    u32.EnumWindows(look, 0)
    for hwnd in found[:1]:
        if u32.IsIconic(wintypes.HWND(hwnd)):
            u32.ShowWindow(wintypes.HWND(hwnd), 9)    # SW_RESTORE
        u32.SetForegroundWindow(wintypes.HWND(hwnd))


class Updater:
    """Looks once per launch. ready = the checked installer to run when the window closes."""

    def __init__(self):
        self.ready = self.proc = None
        self.closing = False
        threading.Thread(target=self.look, daemon=True).start()

    def curl(self, url, out, *args):
        # Windows' own curl: it uses Windows' certificates and goes on with a half download.
        curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
        self.proc = subprocess.Popen([str(curl), "-fsSL", "--retry", "2", *args, "-o", str(out), url],
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        if self.closing:
            self.proc.kill()
        return self.proc.wait() == 0

    def look(self):
        try:
            self._look()
        except Exception as e:                        # offline, no space, a bad answer: next launch
            try:
                UPDATE.mkdir(exist_ok=True)
                (UPDATE / "error.txt").write_text(f"{time.ctime()}: {type(e).__name__}: {e}", encoding="utf-8")
            except OSError:
                pass

    def _look(self):
        num = lambda v: tuple(int(x) for x in v.split("."))        # noqa: E731
        UPDATE.mkdir(exist_ok=True)
        told = UPDATE / "latest.json"
        if not self.curl(LATEST, told, "--max-time", "60"):
            raise RuntimeError("the update check got no answer")
        new = json.loads(told.read_text(encoding="utf-8"))
        if num(new["version"]) <= num(VERSION):
            shutil.rmtree(UPDATE, ignore_errors=True)              # the installer that made this copy
            return
        if not new["url"].startswith(FROM):
            raise RuntimeError(f"unexpected download address {new['url']}")
        exe = UPDATE / f"InnocentFox-Setup-{new['version']}.exe"
        for old in UPDATE.glob("InnocentFox-Setup-*"):
            if not old.name.startswith(exe.name):
                old.unlink()
        if not exe.exists():
            part = exe.with_name(exe.name + ".part")
            if not self.curl(new["url"], part, "-C", "-") and not self.whole(part, new):
                raise RuntimeError("the download stopped; the next launch goes on from there")
            part.replace(exe)
        if not self.whole(exe, new):
            exe.unlink()
            raise RuntimeError("the download did not match its checksum")
        self.ready = exe

    @staticmethod
    def whole(path, new):
        if not path.exists():
            return False
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == new["sha256"]

    def finish(self):
        """The window is closed: stop a download, or put the new version in.
        The installer waits until this process is gone. /D goes last and takes no quotes (NSIS)."""
        self.closing = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        if self.ready:
            subprocess.Popen(f'"{self.ready}" /S /UPDATE /D={APP.parent}', cwd=os.environ.get("TEMP"))


def main():
    if not first():
        return show_open_window()
    os.chdir(Path.home())                             # never hold the program folder open
    from ifox.desktop import main_safe
    updater = Updater()
    main_safe()
    updater.finish()


if __name__ == "__main__":
    sys.exit(main())
