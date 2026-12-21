"""The Windows installer end to end, in a throwaway folder: install, launch, Adorea, update, uninstall.

  python installer/build.py --fast --addon <adorea 0.1.2> --out old.exe
  python installer/build.py --fast --addon <adorea 0.1.4> --version 0.9.9 --out next.exe
  python tests/installer/run_installer.py old.exe next.exe

The release file itself, which ships the current Adorea: add the word current.
old.exe ships an old Adorea on purpose: the first launch has to fetch the current one from the live
site. Real windows open for about a minute. The person's own Innocent Fox, profiles and shortcuts
are not touched: another folder, another IFOX_HOME, another name (/NAME=).
Every process gets a PATH with Windows only, and no PYTHON* variables.
One thing stays by design of NSIS: the uninstaller's 200 KB copy in the temp folder (~nsu.tmp).
Does not cover: signing in to Adorea, filling a form, SmartScreen, a computer other than this one.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import winreg
import zipfile
from ctypes import wintypes
from hashlib import file_digest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OLD, NEXT = (Path(p).resolve() for p in sys.argv[1:3])
NAME = "Innocent Fox Test"
T = Path(tempfile.mkdtemp(prefix="ifox-setup-")).resolve()
DIR, HOME = T / "Innocent Fox", T / "home"
APP, PYW = DIR / "app", DIR / "app" / "python" / "pythonw.exe"
FIREFOX = APP / "browser" / "firefox" / "firefox.exe"
MENU = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"
DESKTOP = Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,
               r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"), "Desktop")[0]
               .replace("%USERPROFILE%", os.environ["USERPROFILE"]))
UNINST = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}"
XPI = "adorea@lientertainment.site.xpi"
SITE = T / "site"
SITE.mkdir()

env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "IFOX"))}
env.update(PATH=r"C:\Windows\System32;C:\Windows", IFOX_HOME=str(HOME))
u32, k32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
k32.OpenProcess.restype = wintypes.HANDLE
fails = 0


def check(name, ok, got=""):
    global fails
    fails += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  [{got}]" if got != "" else ""), flush=True)


class Files(SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(SITE))

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/"
env.update(IFOX_UPDATE_URL=URL + "latest.json", IFOX_UPDATE_FROM=URL)


def snapshot():
    """Places a program can leave things: shortcuts, program and Mozilla folders, the registry."""
    seen = set()
    la, ad = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
    for top, deep in ((la, 0), (ad, 0), (Path.home(), 0), (DESKTOP, 0), (Path(tempfile.gettempdir()), 0),
                      (Path(os.environ["PROGRAMDATA"]), 0), (la / "Programs", 1), (la / "InnocentFox", 0),
                      (la / "Mozilla", 2), (ad / "Mozilla", 2), (ad / r"Microsoft\Windows\Start Menu", 3)):
        def walk(p, d):
            try:
                kids = list(p.iterdir())
            except OSError:
                return
            for x in kids:
                seen.add(str(x))
                if d and x.is_dir():
                    walk(x, d - 1)
        walk(top, deep)
    for key in (r"Software\Mozilla", r"Software\Microsoft\Windows\CurrentVersion\Uninstall", r"Software\Clients",
                r"Software\Microsoft\Windows\CurrentVersion\Run", r"Software\RegisteredApplications",
                r"Software\Classes\AppUserModelId", r"Software\Classes\CLSID"):
        out = subprocess.run(["reg", "query", rf"HKCU\{key}", "/s"], capture_output=True, text=True, errors="replace").stdout
        at = ""
        for line in out.splitlines():
            if line.startswith("HKEY"):
                at = line
                seen.add(at)
            elif line.strip():
                seen.add(f"{at} -> {line.strip().split('    ')[0]}")
    return {x for x in seen if str(T).lower() not in x.lower() or x.startswith("HKEY")}


def image(pid):
    """The program a process runs ("" if it is gone or not ours to ask)."""
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(n))
    k32.CloseHandle(wintypes.HANDLE(h))
    return buf.value


def windows():
    """Titles of the test copy's browser windows, by handle."""
    out = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(h, _):
        cls, title, pid = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256), wintypes.DWORD()
        u32.GetClassNameW(wintypes.HWND(h), cls, 256)
        if cls.value == "MozillaWindowClass" and u32.IsWindowVisible(wintypes.HWND(h)):
            u32.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(pid))
            if image(pid.value).lower() == str(FIREFOX).lower():
                u32.GetWindowTextW(wintypes.HWND(h), title, 256)
                out[h] = title.value
        return True

    u32.EnumWindows(look, 0)
    return out


def until(what, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if x := what():
            return x
        time.sleep(0.2)
    return what()


def close():
    for h in windows():
        u32.PostMessageW(wintypes.HWND(h), 0x10, 0, 0)         # WM_CLOSE, as the X button
    return until(lambda: not running(), 40)


def running():
    """Processes of the test copy."""
    pids, n = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    k32.K32EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(n))
    return [x for p in pids[:n.value // 4] if (x := image(p)).lower().startswith(str(T).lower())]


def adorea():
    try:
        with zipfile.ZipFile(HOME / "addons" / XPI) as z:
            return json.loads(z.read("manifest.json"))["version"]
    except OSError:
        return None


def in_profile():
    """The Adorea version the open window really runs, from the profile's own list."""
    try:
        d = json.loads((HOME / "profiles" / "main" / "extensions.json").read_text(encoding="utf-8"))
        return next((a["version"] for a in d["addons"] if a["id"] == XPI[:-4] and a["active"]), None)
    except (OSError, ValueError):
        return None


def run(exe, *args, wait=True):
    line = f'"{exe}" ' + " ".join(args)
    p = subprocess.Popen(line, env=env, cwd=r"C:\Windows")
    return p.wait(120) if wait else p


def publish(version, exe=None):
    d = {"version": version, "url": URL + "next.exe", "sha256": "0" * 64}
    if exe:
        shutil.copyfile(exe, SITE / "next.exe")
        with open(exe, "rb") as f:
            d["sha256"] = file_digest(f, "sha256").hexdigest()
    (SITE / "latest.json").write_text(json.dumps(d))


# Pressed inside the installed copy, by its own Python and its own ifox, as a person's click does.
PRESS = r'''
import json, os, runpy, sys, time
from pathlib import Path
start = runpy.run_path(sys.argv[1], run_name="installed")      # sets the paths, starts nothing
import argparse
from ifox import sidebar
from ifox.desktop import Desk
b = Desk(argparse.Namespace(name="main", place=None, device=None, url="about:blank"), None).open("main", True, "", None)
tabs = "return win.gBrowser.tabs.map(t => t.linkedBrowser.currentURI.spec)"
out = {"python": sys.executable, "path": sys.path, "firefox": str(b.binary), "profile": str(b.folder)}
time.sleep(2)                       # the page is about:blank for a moment
out["welcome"] = b.call("chrome", code=tabs)
b.call("chrome", code="win.document.getElementById('adorea-button').click(); return true")
time.sleep(3)
out["tab"] = b.call("chrome", code="""
const br = win.gBrowser.selectedBrowser;
return { url: br.currentURI.spec, title: br.contentTitle }""")
b.open("https://example.com/")
b.call("chrome", code="win.document.getElementById('adorea-button').click(); return true")
time.sleep(3)
out["float"] = b.call("chrome", code="""
const out = [];
for (const w of Services.wm.getEnumerator("ifox:float")) out.push(w.gBrowser.selectedBrowser.currentURI.spec + " | " + w.gBrowser.selectedBrowser.contentTitle);
return out""")
out["version"] = b.call("chrome", code="""
const { AddonManager } = win.ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
return (await AddonManager.getAddonByID(args[0]))?.version""", args=[sidebar.ADOREA_ID])
b.close()
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
'''

before = snapshot()
try:
    print("install and first launch", flush=True)
    publish("0.0.1")
    t = time.time()
    setup = run(OLD, f'/NAME="{NAME}"', f"/D={DIR}", wait=False)
    w = until(windows, 90)
    check("a browser window opens by itself", bool(w), f"{time.time() - t:.0f} s after opening the file")
    check("the installer has closed", until(lambda: setup.poll() is not None, 5), setup.poll())
    first = until(in_profile, 40)
    with zipfile.ZipFile(APP / "browser" / "firefox" / "addons" / XPI) as z:
        shipped = json.loads(z.read("manifest.json"))["version"]
    check("the first window runs the site's current Adorea", first == adorea() and (first != shipped or "current" in sys.argv),
          f"shipped {shipped}, runs {first}")
    check("Start menu and desktop shortcuts", (MENU / f"{NAME}.lnk").exists() and (DESKTOP / f"{NAME}.lnk").exists())
    check("profile in its own home", (HOME / "profiles" / "main" / "ifox-profile.json").exists())
    extra = [p.name for p in MENU.iterdir() if str(p) not in before and p.name != f"{NAME}.lnk"]
    check("no extra Private Browsing shortcut", not extra, extra or "")

    print("the icon again while it is open", flush=True)
    n = len(windows())
    t = time.time()
    run(PYW, f'"{APP / "start.py"}"')
    check("no second window, no error", len(windows()) == n and time.time() - t < 10, f"{time.time() - t:.1f} s")
    check("closing the window ends every process", close(), running())

    print("the A button", flush=True)
    (T / "press.py").write_text(PRESS, encoding="utf-8")
    run(PYW, f'"{T / "press.py"}" "{APP / "start.py"}" "{T / "press.json"}"')
    r = json.loads((T / "press.json").read_text()) if (T / "press.json").exists() else {}
    if not r:
        check("the test script ran", False)
    else:
        check("only the installed Python, ifox and browser", all(str(T).lower() in x.lower() for x in
              (r["python"], r["firefox"], r["profile"], *r["path"])), r["path"])
        check("the welcome page opens", any("welcome" in x for x in r["welcome"]), r["welcome"])
        check("A opens Adorea's tab", r["tab"]["url"].endswith("/sidepanel.html"), r["tab"]["title"])
        check("A on a web page opens the floating window", len(r["float"]) == 1 and "float.html" in r["float"][0], r["float"])
        check("Adorea version", r["version"] == first, r["version"])

    print("closed the moment it shows", flush=True)
    (HOME / "desktop.log").unlink(missing_ok=True)
    run(PYW, f'"{APP / "start.py"}"', wait=False)
    until(windows, 60)
    check("no error box, every process ends", close() and not (HOME / "desktop.log").exists(), running())

    print("update", flush=True)
    kept = (HOME / "profiles" / "main" / "ifox-profile.json").read_bytes()
    (DESKTOP / f"{NAME}.lnk").unlink()                    # the person removed it: an update must not bring it back
    publish("0.9.9")                                      # a checksum that does not fit
    shutil.copyfile(OLD, SITE / "next.exe")
    run(PYW, f'"{APP / "start.py"}"', wait=False)
    until(windows, 60)
    check("a file with the wrong checksum is refused", bool(until((DIR / "update" / "error.txt").exists, 30))
          and "checksum" in (DIR / "update" / "error.txt").read_text())
    close()
    check("the old version stays", (APP / "version.txt").read_text() != "0.9.9")
    publish("0.9.9", NEXT)
    run(PYW, f'"{APP / "start.py"}"', wait=False)
    until(windows, 60)
    until((DIR / "update" / "InnocentFox-Setup-0.9.9.exe").exists, 40)
    time.sleep(2)
    close()
    done = until(lambda: (APP / "version.txt").exists() and (APP / "version.txt").read_text() == "0.9.9", 60)
    check("closing the window puts the new version in", bool(done))
    until(lambda: not running(), 30)
    run(PYW, f'"{APP / "start.py"}"', wait=False)
    check("the new version opens", bool(until(windows, 60)))
    check("same profile", (HOME / "profiles" / "main" / "ifox-profile.json").read_bytes() == kept)
    check("the used installer is deleted", bool(until(lambda: not (DIR / "update").exists(), 15)))
    check("the removed desktop shortcut stays removed", not (DESKTOP / f"{NAME}.lnk").exists())

    print("uninstall", flush=True)
    un = DIR / "uninstall.exe"
    cmd = subprocess.Popen(f'"{un}" /S /PURGE', env=env)
    time.sleep(3)
    check("waits while the browser is open", FIREFOX.exists() and bool(windows()))
    close()
    # NSIS works from a copy of the uninstaller in the temp folder, gone when it is done.
    until(lambda: not DIR.exists() and not HOME.exists(), 60)
    until(lambda: not running(), 20)
    time.sleep(3)
    check("program folder gone", not DIR.exists(), [str(p) for p in DIR.rglob("*")][:5] if DIR.exists() else "")
    check("profiles and Adorea's data gone", not HOME.exists(), [str(p) for p in HOME.rglob("*")][:5] if HOME.exists() else "")
    left = sorted(x for x in snapshot() - before)
    mine = [x for x in left if str(T).lower() in x.lower() or "nnocent" in x or "Mozilla" in x]
    check("nothing left in folders or registry", not mine, mine or "")
    print("  other changes meanwhile (not ours unless named above):", [x for x in left if x not in mine][:8])
finally:
    server.shutdown()
    if "keep" not in sys.argv:
        shutil.rmtree(T, ignore_errors=True)

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(bool(fails))
