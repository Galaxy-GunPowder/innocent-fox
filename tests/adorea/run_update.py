"""Does an installed Adorea bring itself up to date, and only when it should?

Opens real windows the way ifox-open does (Desk), headless, in a throwaway IFOX_HOME, against a
local server standing in for our site. Needs signed Adorea files (closed, not in this repo).
  python tests/adorea/run_update.py --addons path/to/dist
Covers: the open window switching to an update, newer, same, older, same size but newer, bad files, offline, a slow site, scripted runs.
Does not cover: the live site, a proxy, a run with no Adorea kept.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--addons", type=Path, default=ROOT.parent / "web-agent" / "dist",
                help="folder with adorea-ifox-0.1.1.xpi, -0.1.2.xpi and -0.1.3.xpi")
a = ap.parse_args()
OLDER, KEPT, NEWER = ((a.addons / f"adorea-ifox-{v}.xpi").read_bytes() for v in ("0.1.1", "0.1.2", "0.1.3"))

site = {"body": b"", "status": 200, "delay": 0}
asked = []


class Site(BaseHTTPRequestHandler):
    def answer(self):
        asked.append(self.command)
        time.sleep(site["delay"])
        self.send_response(site["status"])
        self.send_header("Content-Length", str(len(site["body"])))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(site["body"])

    do_GET = do_HEAD = answer

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/adorea.xpi"

# Before ifox is imported: it reads these once. IFOX_HOME alone does not move the profiles on the
# build machine (ifox/profile.py ROOT), and a test must never open a person's own.
HOME = Path(tempfile.mkdtemp(prefix="ifox-update-"))
os.environ.update(IFOX_HOME=str(HOME), IFOX_PROFILES=str(HOME / "profiles"), IFOX_ADOREA_URL=URL, MOZ_HEADLESS="1")
sys.path.insert(0, str(ROOT))
from ifox import Browser, profile, sidebar  # noqa: E402
from ifox.desktop import Desk  # noqa: E402

assert profile.ROOT.is_relative_to(HOME) and sidebar.ADOREA.is_relative_to(HOME)

VERSION = """
const { AddonManager } = win.ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const a = await AddonManager.getAddonByID(args[0]);
return a && a.isActive ? a.version : null;
"""
DATA = sidebar.ADDON_DATA / "keep.txt"
fails = 0
finished = threading.Event()
real_update = sidebar.update_adorea


def update(b):                       # Desk starts this one: the real check, and a sign when it ends
    real_update(b)
    finished.set()


sidebar.update_adorea = update


def check(name, ok, got=""):
    global fails
    fails += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  [{got}]" if not ok else ""), flush=True)


NOW = [None]       # the version the last window runs once its update check ended


def window(wait=True):
    """One window opened by hand: the Adorea version it runs, after its update check ended."""
    finished.clear()
    desk = Desk(argparse.Namespace(name="main", place=None, device=None, url="about:blank"), None)
    b = desk.open("main", True, "", None)
    early = not finished.is_set()
    try:
        running = b.call("chrome", code=VERSION, args=[sidebar.ADOREA_ID])
        if wait and not finished.wait(60):
            check("the update check ended", False)
        if wait:
            NOW[0] = b.call("chrome", code=VERSION, args=[sidebar.ADOREA_ID])
    finally:
        b.close()
    return running, early


def case(name, body=b"", status=200, kept=KEPT, seen=None, url=URL, delay=0):
    print(name, flush=True)
    shutil.rmtree(HOME / "addons", ignore_errors=True)
    shutil.rmtree(HOME / "profiles", ignore_errors=True)
    sidebar.ADDONS.mkdir(parents=True)
    sidebar.ADOREA.write_bytes(kept)
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text("mine")
    if seen:
        sidebar.CHECKED.write_text(json.dumps(seen))
    sidebar.ADOREA_URL = url
    site.update(body=body, status=status, delay=delay)
    asked.clear()


def after(kept, first, then, gets=None):
    """Two launches: what each ran, what is kept, what was downloaded."""
    got, _ = window()
    check(f"this window runs {first}", got == first, got)
    check(f"after its update check, the same window runs {then}", NOW[0] == then, NOW[0])
    n = asked.count("GET")
    if gets is not None:
        check(f"downloads: {gets}", n == gets, n)
    check("the kept file is the right one, whole", sidebar.ADOREA.read_bytes() == kept)
    left = [p.name for p in sidebar.ADDONS.iterdir() if p.name.startswith("adorea.download")]
    check("no half download left behind", not left, left)
    got, _ = window()
    check(f"the next window runs {then}", got == then, got)
    check("addon-data untouched", DATA.read_text() == "mine")


def changed(xpi):
    """The same add-on with one file altered: its stamp no longer fits."""
    out = HOME / "changed.xpi"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z, zipfile.ZipFile(HOME / "src.xpi") as src:
        for n in src.namelist():
            z.writestr(n, src.read(n) + (b"\n" if n == "manifest.json" else b""))
    return out.read_bytes()


(HOME / "src.xpi").write_bytes(NEWER)
now = time.time()
try:
    case("newer on the site", NEWER)
    after(NEWER, "0.1.2", "0.1.3", gets=1)
    check("the second launch asked only the size", asked.count("GET") == 1, asked)

    case("same version", KEPT)
    after(KEPT, "0.1.2", "0.1.2", gets=1)
    check("the second launch asked only the size", asked.count("GET") == 1, asked)

    case("older on the site", OLDER)
    after(KEPT, "0.1.2", "0.1.2", gets=1)
    check("the second launch asked only the size", asked.count("GET") == 1, asked)

    case("newer, same size as last seen, looked a day ago", NEWER,
         seen={"size": len(NEWER), "version": [0, 1, 2], "time": now - 86400})
    after(KEPT, "0.1.2", "0.1.2", gets=0)

    case("newer, same size as last seen, looked 8 days ago", NEWER,
         seen={"size": len(NEWER), "version": [0, 1, 2], "time": now - 8 * 86400})
    after(NEWER, "0.1.2", "0.1.3", gets=1)

    case("0.1.3 was seen, then 0.1.2 put back by hand", NEWER,
         seen={"size": len(NEWER), "version": [0, 1, 3], "time": now})
    after(NEWER, "0.1.2", "0.1.3", gets=1)

    for name, body, status in (
            ("bad file: cut short", NEWER[:500_000], 200),
            ("bad file: changed after stamping", changed(NEWER), 200),
            ("bad file: a web page", b"<!doctype html><p>Checking your browser", 200),
            ("the server answers 503", b"busy", 503)):
        case(name, body, status)
        after(KEPT, "0.1.2", "0.1.2")
        check("the failure is noted", "error" in json.loads(sidebar.CHECKED.read_text()))
        site.update(body=NEWER, status=200)
        window()
        check("a good file is taken at the next launch", sidebar.ADOREA.read_bytes() == NEWER)

    case("offline", url="http://127.0.0.1:9/adorea.xpi")
    after(KEPT, "0.1.2", "0.1.2")
    check("the failure is noted", "error" in json.loads(sidebar.CHECKED.read_text()))

    case("slow site (8 s an answer)", NEWER, delay=8)
    _, early = window(wait=False)
    check("the window did not wait for it", early)
    check("closed in the middle: the kept file is whole", sidebar.ADOREA.read_bytes() == KEPT)
    finished.wait(60)

    case("scripted Browser()", NEWER)
    with Browser(headless=True) as b:
        time.sleep(5)
        got = b.call("chrome", code=VERSION, args=[sidebar.ADOREA_ID])
    check("never asks the site", not asked, asked)
    check("the kept file is unchanged", sidebar.ADOREA.read_bytes() == KEPT)
    check("Adorea is off", got is None, got)
finally:
    server.shutdown()
    shutil.rmtree(HOME, ignore_errors=True)

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(bool(fails))
