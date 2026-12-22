"""Toolbar buttons and their pages for a person using Innocent Fox by hand.

Welcome: a page in front each time Innocent Fox is launched by hand, saying what
the two buttons do. Scripted Browser() runs never get it.
Profile: a page in its own tab. Pick a profile, change its settings, run it
(the window reloads with that profile), make a new one, wipe one's history.
It is a tab, not a sidebar, so the page beside it keeps its full width.
Adorea (the "A" button): once its add-on is in, a small window that stays on top
of the web page in front (description, résumé, autofill), or Adorea's own tab
when no web page is in front; otherwise a short introduction in the sidebar with Install and Load. The add-on is a normal
Firefox add-on stamped with our key (privileged: it may use browser.ifox). It
ships inside the browser download (addons/ beside firefox.exe); that copy, or a
newer one downloaded or loaded, is kept in HOME/addons, and every window opened
by hand runs that one file, whatever the profile. After the window opens, a newer
version on our site replaces that file, and the open window switches to it (update_adorea).
Only the very first launch asks the site before Adorea starts, so it runs the current one at once.
Its data (settings, profiles, résumés) is kept in HOME/addon-data, not in any
profile, and its sign-in in memory only.
(Firefox's own app-wide add-on folder is not used: release builds refuse add-ons
placed there, a guard against software dropping add-ons in, and it stays on.)

The pages are chrome:// pages registered while the browser runs (ui/setup.js):
websites can't load or see them. A panel sends {"event": name, "data": ...}
over the agent pipe; Python answers by pushing new state into the page.
Profiles live here in Python, so the browser never reads a profile file.
"""
import json
import os
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from . import fingerprint as fp
from . import profile as pf
from . import story
from . import versions
from .browser import HAND_ADDONS
from .install import HOME
from .network import parse

UI = Path(__file__).with_name("ui")
ADOREA_ID = "adorea@lientertainment.site"
ADDONS = HAND_ADDONS
ADOREA = ADDONS / f"{ADOREA_ID}.xpi"
ADDON_DATA = HOME / "addon-data"
# Adorea's floating window: the A button opens it, always on top, when a web page is in front.
FLOAT = "ifox/float.html"
# The Adorea add-on alone, never a second browser. /static/ passes our edge without its check.
ADOREA_URL = os.environ.get("IFOX_ADOREA_URL",
                            "https://adorea.lientertainment.site/static/adorea/download/adorea.xpi")
# What the last update check saw on the site: {size, version, time}, plus the last failure if any.
CHECKED = ADDONS / "adorea.checked.json"
LOOK_AGAIN = 7 * 24 * 3600      # a file of the same size is still downloaded and read this often
FIRST_WAIT = 15                 # seconds the very first launch waits for the site's copy

# Our pages, in the sidebar or in tabs (chrome:// tabs run in this process).
PAGES = """
const pages = id => {
  const out = [];
  for (const w of Services.wm.getEnumerator("navigator:browser")) {
    for (const br of [w.SidebarController?.browser, ...w.gBrowser.browsers]) {
      if (br?.currentURI?.spec.startsWith(`chrome://${id}/`)) out.push({ w, br });
    }
  }
  return out;
};
"""
PUSH = PAGES + """
const [id, json] = args;
for (const { br } of pages(id)) {
  const cw = br.contentWindow;
  if (cw) cw.dispatchEvent(new cw.CustomEvent("ifox-state", { detail: json }));
}
return null;
"""
# Before the window closes: our tabs go, so the profile's saved tabs never hold them.
CLOSE_TABS = PAGES + """
const [id] = args;
for (const { w, br } of pages(id)) {
  const tab = w.gBrowser.getTabForBrowser(br);
  if (tab) w.gBrowser.removeTab(tab, { animate: false });
}
return null;
"""

# The window's place and size, and the open panel, to carry into the next window.
WINDOW = """
const SC = win.SidebarController;
return {
  screenX: String(win.screenX), screenY: String(win.screenY),
  width: String(win.outerWidth), height: String(win.outerHeight),
  sizemode: win.windowState === win.STATE_MAXIMIZED ? "maximized" : "normal",
  panel: SC.isOpen ? SC.currentID : "",
};
"""


# Panels

def adorea_panel(addon=None):
    """Adorea's own tab if it runs in this window (addon = start_adorea's answer), else the
    introduction in the sidebar."""
    intro = {"id": "adorea", "label": "Adorea", "heading": "Adorea", "tooltip": "Adorea: fills job applications for you",
             "folder": (UI / "adorea").as_uri() + "/", "page": "intro.html", "icon": "a.png"}
    if addon and addon.get("ok"):
        base = f"moz-extension://{addon['host']}"
        panel = {**intro, "tooltip": "Adorea", "tab": True, "url": f"{base}/sidepanel.html"}
        if _has(ADOREA, FLOAT):                             # Adorea 0.1.4 and newer
            panel.update(float=f"{base}/{FLOAT}", tooltip="Adorea: fill this page")
        return panel
    return intro


def panels(addon=None):
    return [
        {"id": "ifox-profiles", "label": "Profile", "heading": "Profiles", "tooltip": "Profiles: run another profile, change settings",
         "folder": UI.as_uri() + "/", "page": "profiles.html", "icon": "icon.svg", "tab": True},
        adorea_panel(addon),
    ]


# What a file is, without installing it: the id, the version, and whose stamp it carries.
CHECK = """
const { AddonManager } = win.ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const { FileUtils } = win.ChromeUtils.importESModule("resource://gre/modules/FileUtils.sys.mjs");
const errs = Object.fromEntries(Object.entries(AddonManager).filter(([k]) => k.startsWith("ERROR_")).map(([k, v]) => [v, k]));
const inst = await AddonManager.getInstallForFile(new FileUtils.File(args[0]));
if (!inst || inst.state === AddonManager.STATE_DOWNLOAD_FAILED) return { ok: false, error: errs[inst?.error] || "unreadable" };
const a = inst.addon;
const out = { ok: true, id: a?.id, version: a?.version, privileged: a?.signedState === AddonManager.SIGNEDSTATE_PRIVILEGED };
inst.cancel();
return out;
"""

# Adorea in this window, from the one kept file: put in when this profile lacks it or has another
# version, switched on (a scripted run turns it off), its sign-in handed back. Refused unless stamped
# by us, before anything is installed.
START = """
const { AddonManager } = win.ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const { FileUtils } = win.ChromeUtils.importESModule("resource://gre/modules/FileUtils.sys.mjs");
const [path, id, session] = args;
const errs = Object.fromEntries(Object.entries(AddonManager).filter(([k]) => k.startsWith("ERROR_")).map(([k, v]) => [v, k]));
if (session) win.ChromeUtils.importESModule("resource://gre/modules/ifox/store.sys.mjs").store.restore(id, session);
let a = await AddonManager.getAddonByID(id);
const inst = await AddonManager.getInstallForFile(new FileUtils.File(path));
if (!inst || inst.state === AddonManager.STATE_DOWNLOAD_FAILED) return { ok: false, error: errs[inst?.error] || "unreadable" };
if (inst.addon?.id !== id || inst.addon.signedState !== AddonManager.SIGNEDSTATE_PRIVILEGED) {
  inst.cancel();
  return { ok: false, error: "the kept file is not Adorea stamped by Innocent Fox" };
}
if (a && a.version === inst.addon.version && a.isPrivileged) {
  inst.cancel();
} else {
  try { await inst.install(); } catch (e) {}
  if (inst.state !== AddonManager.STATE_INSTALLED) return { ok: false, error: errs[inst.error] || `state ${inst.state}` };
  a = await AddonManager.getAddonByID(id);
}
if (!a.isActive) await a.enable();
for (let i = 0; i < 50 && !win.WebExtensionPolicy.getByID(id); i++) await new Promise(r => win.setTimeout(r, 100));
const p = win.WebExtensionPolicy.getByID(id);
return { ok: !!p, id, version: a.version, privileged: a.isPrivileged, host: p?.mozExtensionHostname };
"""

# Fetches the add-on through the browser itself (its own connection, as a person's download is).
FETCH = """
const [url, path] = args;
let r;
try { r = await win.fetch(url, { cache: "no-store", credentials: "omit" }); }
catch (e) { return { ok: false, error: String(e && e.message || e) }; }
if (!r.ok) return { ok: false, status: r.status };
const bytes = new Uint8Array(await r.arrayBuffer());
await win.IOUtils.write(path, bytes);
return { ok: true, size: bytes.length };
"""

# The size of the file on the site, without downloading it: the site sends no version, date or ETag.
SIZE = """
let r;
try { r = await win.fetch(args[0], { method: "HEAD", cache: "no-store", credentials: "omit" }); }
catch (e) { return { ok: false, error: String(e && e.message || e) }; }
return { ok: r.ok, status: r.status, size: Number(r.headers.get("content-length")) || 0 };
"""


def _has(path, name):
    try:
        with zipfile.ZipFile(path) as z:
            return name in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


#: The welcome page: in front each time the browser is launched by hand, a profile switch included.
WELCOME = "chrome://ifox-profiles/content/welcome.html"


def bundled(binary):
    """The Adorea copy shipped inside the browser download, beside firefox.exe."""
    return Path(binary).parent / "addons" / f"{ADOREA_ID}.xpi"


def _version(path):
    try:
        with zipfile.ZipFile(path) as z:
            return tuple(int(x) for x in json.loads(z.read("manifest.json"))["version"].split("."))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return ()


def take_bundled(binary):
    """The copy shipped with the browser becomes the kept one when none is kept or it is newer.
    A newer copy installed from the site or loaded by hand stays. START still checks the stamp."""
    src = bundled(binary)
    if not src.is_file() or _version(src) <= _version(ADOREA):
        return False
    ADDONS.mkdir(parents=True, exist_ok=True)
    tmp = ADDONS / "adorea.bundled"
    shutil.copyfile(src, tmp)
    os.replace(tmp, ADOREA)
    return True


def install(b, show="", welcome=False, session=None):
    """Add the buttons and panels to browser b; show = a panel id to open now.
    Adorea comes first, from the one kept file (START): the copy shipped with the browser, or a
    newer one downloaded or loaded. session = its sign-in from the last window, handed back
    (memory only). welcome = open the welcome page in front (every launch by hand)."""
    addon = None
    fresh = not ADOREA.exists()
    if take_bundled(b.binary) and fresh:            # slow or offline: the shipped copy runs, the next launch updates
        t = threading.Thread(target=update_adorea, args=(b,), daemon=True)
        t.start()
        t.join(FIRST_WAIT)
    if ADOREA.exists():
        addon = b.call("chrome", code=START, args=[str(ADOREA), ADOREA_ID, session], _wait=120)
        if not addon.get("ok"):
            addon = None                                # the intro, with Install, stays on the A button
    return b.call("chrome", code=(UI / "setup.js").read_text(encoding="utf-8"),
                  args=[panels(addon), show, WELCOME if welcome else ""])


def push(b, panel_id, state):
    b.call("chrome", code=PUSH, args=[panel_id, json.dumps(state)])


def close_tabs(b, panel_id):
    b.call("chrome", code=CLOSE_TABS, args=[panel_id])


def window_of(b):
    return b.call("chrome", code=WINDOW)


def place_window(folder, w):
    """Make the next profile's window open where this one was (Firefox reads xulstore.json at start)."""
    if not w:
        return
    path = Path(folder) / "xulstore.json"
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        store = {}
    main = store.setdefault("chrome://browser/content/browser.xhtml", {}).setdefault("main-window", {})
    main.update({k: w[k] for k in ("screenX", "screenY", "width", "height", "sizemode")})
    Path(folder).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store), encoding="utf-8")


# Profiles panel: what it shows

def _proxy_text(url):
    if not url:
        return ""
    x = parse(url)
    return f"{x.scheme}://{x.user + ':***@' if x.user else ''}{x.host}:{x.port}"


def _row(name, open_name):
    if name == pf.DEFAULT:
        return {"name": name, "title": "Default", "about": "New device every start, nothing kept",
                "open": open_name == name, "editable": False, "settings": {}}
    p = pf.load(name)
    s, f = p.settings, p.fingerprint
    host = parse(s["proxy"]).host if s["proxy"] else "No proxy"
    langs = s["langs"]
    own = lambda k, v: "" if s[k] is None else v          # noqa: E731  "" = the device's
    return {
        "name": name, "title": name, "open": open_name == name, "editable": True,
        "about": f"{host}, {f.device}",
        # Every setting as the text the page edits; "" = auto / the device's value (see `shown`).
        "settings": {
            "proxy": _proxy_text(s["proxy"]),
            "timezone": "" if s["timezone"] == "auto" else s["timezone"],
            "langs": "" if langs == "auto" else ", ".join(langs),
            "device": f.device,
            "version": s["version"] or versions.table()["base"],
            "cores": own("cores", str(s["cores"])),
            "screen": own("screen", f"{s['screen'][0]}x{s['screen'][1]}" if s["screen"] else ""),
            "dpr": own("dpr", str(s["dpr"])),
            "touch": own("touch", str(s["touch"])),
            "gpu_mode": s["gpu_mode"],
            "gpu": own("gpu", " | ".join(s["gpu"]) if s["gpu"] else ""),
            "seed": f"{f.seed:08x}",
            "prefs": "\n".join(f"{k} = {json.dumps(v)}" for k, v in s["prefs"].items()),
        },
        # What the device gives when a setting is left empty.
        "shown": {
            "cores": f"{f.cores}, from the device",
            "screen": f"{f.screen[0]}x{f.screen[1]}, from the device",
            "dpr": f"{f.dpr}, from the device",
            "touch": f"{f.extra.get('touch', 0)}, from the device",
            "gpu": f"{f.gpu[0]} | {f.gpu[1]}, from the device",
        },
        "sees": {
            # The launcher names the profile's version (browser.py), not the fingerprint's default.
            "user agent": fp.user_agent(f"{s['version'] or versions.table()['base']}.0"),
            "screen": f"{round(f.screen[0] / f.dpr)}x{round(f.screen[1] / f.dpr)} at {f.dpr}x",
            "graphics": f"{f.gpu[1]}" if f.gpu_mode == "fake" else "this computer's own GPU",
        },
    }


def profile_about(name):
    """What the profile has been used for (ifox/story.py), for the Profiles page."""
    if name == pf.DEFAULT:
        return {"name": name, "none": "Nothing is kept: every start is a new device with no history."}
    p = pf.load(name)
    return {"name": name, **story.about(p.folder, p.sessions())}


def exit_text(b):
    x = b.exit or {}
    if not b.profile.settings.get("proxy"):
        return "No proxy: this computer's connection"
    where = ", ".join(v for v in (x.get("city"), x.get("country"), x.get("ip")) if v)
    return f"Exit: {where}" if where else "Exit not checked"


def profiles_state(b, busy="", error="", select=""):
    open_name = b.profile.name
    return {
        "profiles": [_row(n, open_name) for n in pf.names()],
        "exit": exit_text(b),
        "devices": [{"value": d, "label": d} for d in pf.DEVICES],
        "versions": [{"value": v, "label": f"Firefox {v}"} for v in pf.VERSIONS],
        "busy": busy, "error": error, "select": select,
    }


# Profiles panel: what it asks for

def settings_from_form(p, changes):
    """The panel's text fields as profile settings."""
    out = {}
    for k, v in changes.items():
        v = v.strip()
        if k == "proxy":
            if "***" in v and p.settings["proxy"]:          # the shown login, kept
                v = v.replace("***", parse(p.settings["proxy"]).password, 1)
            out["proxy"] = v or None
        elif k == "timezone":
            out["timezone"] = v or "auto"
        elif k == "langs":
            out["langs"] = [x.strip() for x in v.split(",") if x.strip()] if v else "auto"
        elif k in ("device", "version", "gpu_mode"):
            out[k] = v
        elif k in ("cores", "touch"):
            out[k] = _number(k, v, int)
        elif k == "dpr":
            out[k] = _number(k, v, float)
        elif k == "screen":
            if not v:
                out[k] = None
            else:
                w, _, h = v.lower().replace(" ", "").partition("x")
                if not (w.isdigit() and h.isdigit()):
                    raise ValueError("Screen takes width x height, like 1920x1080")
                out[k] = (int(w), int(h))
        elif k == "gpu":
            if not v:
                out[k] = None
            else:
                vendor, sep, renderer = v.partition("|")
                if not sep or not vendor.strip() or not renderer.strip():
                    raise ValueError("Graphics card takes vendor | renderer")
                out[k] = (vendor.strip(), renderer.strip())
        elif k == "seed":
            try:
                out[k] = int(v, 16) if v else None
            except ValueError:
                raise ValueError("Canvas seed is a hex number, like 1a2b3c4d") from None
        elif k == "prefs":
            out[k] = _prefs(v)
    return out


_SETTING_NAMES = {"cores": "CPU threads", "touch": "Touch points", "dpr": "Display scale"}


def _number(k, v, kind):
    if not v:
        return None
    try:
        n = kind(v)
    except ValueError:
        raise ValueError(f"{_SETTING_NAMES[k]} takes a number") from None
    if n < 0:
        raise ValueError(f"{_SETTING_NAMES[k]} can't be below 0")
    return n


def _prefs(text):
    """One pref a line, name = value; values read as JSON (true, 3, "text"), else as text."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        name, sep, value = line.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"Extra prefs: {line!r} needs name = value")
        value = value.strip()
        try:
            out[name.strip()] = json.loads(value)
        except ValueError:
            out[name.strip()] = value
    return out


def save_changes(name, changes):
    """Check and save a profile's new settings; raises ValueError/ProfileError with a plain message."""
    if not changes or name == pf.DEFAULT:
        return
    p = pf.load(name)
    p.update(**settings_from_form(p, changes))


# Adorea add-on

def _take(b, tmp, newer=False):
    """Check a downloaded or chosen file and keep it as THE Adorea copy. It must be Adorea, carry a
    stamp, and be privileged: stamped by us, not merely by Mozilla. Nothing is installed here: the
    window reopens and runs it from the kept file (START), as every window by hand does.
    newer = keep it only if its version is above the kept one's."""
    try:
        with zipfile.ZipFile(tmp) as z:
            names = set(z.namelist())
            gecko = json.loads(z.read("manifest.json")).get("browser_specific_settings", {}).get("gecko", {})
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise ValueError("That file is not an Adorea add-on") from None
    if gecko.get("id") != ADOREA_ID:
        raise ValueError("That file is not Adorea: it is another add-on")
    if "META-INF/mozilla.rsa" not in names:
        raise ValueError("That Adorea file has no signature; only a signed copy installs")
    r = b.call("chrome", code=CHECK, args=[str(tmp)], _wait=60)
    if not r.get("ok"):
        raise ValueError(f"Innocent Fox refused that Adorea file ({r.get('error')})")
    if r.get("id") != ADOREA_ID:
        raise ValueError("That file is not Adorea: it is another add-on")
    if not r.get("privileged"):
        raise ValueError("That Adorea file is not signed by Innocent Fox, so it can't act on pages")
    if newer and _version(tmp) <= _version(ADOREA):
        return r
    ADDONS.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, ADOREA)
    return r


def download_adorea(b, newer=False):
    """Fetch Adorea from our server through the browser, check it, keep it (newer: see _take)."""
    ADDONS.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="adorea.download.", dir=ADDONS)     # its own name: two windows may download
    os.close(fd)
    tmp = Path(tmp)
    try:
        r = b.call("chrome", code=FETCH, args=[ADOREA_URL, str(tmp)], _wait=180)
        if not r.get("ok"):
            if r.get("status") == 404:
                raise ValueError("The Adorea download isn't available yet; load an add-on file instead")
            raise ValueError("Adorea download failed: " + (r.get("error") or f"the server answered {r.get('status')}"))
        if tmp.read_bytes()[:2] != b"PK":           # a web page, not the add-on
            raise ValueError("The Adorea download isn't available yet; load an add-on file instead")
        return _take(b, tmp, newer)
    finally:
        tmp.unlink(missing_ok=True)


def _checked():
    try:
        seen = json.loads(CHECKED.read_text(encoding="utf-8"))
        return seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        return {}


def update_adorea(b):
    """A newer Adorea on the site becomes the kept file, and this window switches it on at once
    (owner, 2026-12-22: the first window after a release used to run the old one until reopened).
    Windows opened by hand call this on a thread of its own, after they are open (desktop.py).
    The file is downloaded only when its size changed since the last look, the kept copy is older
    than what was seen then, or a week passed. Any failure leaves the kept copy as it is, is
    noted in CHECKED, and is tried again at the next launch. Never raises."""
    if not ADOREA.exists():                     # not installed: the Install button's job
        return
    seen = _checked()
    try:
        site = b.call("chrome", code=SIZE, args=[ADOREA_URL], _wait=60)
        if not site.get("ok"):
            raise ValueError(site.get("error") or f"the server answered {site.get('status')}")
        if (seen.get("size") == site["size"] and 0 <= time.time() - seen.get("time", 0) < LOOK_AGAIN
                and tuple(seen.get("version", ())) <= _version(ADOREA)):
            return
        r = download_adorea(b, newer=True)
        seen = {"size": site["size"], "version": [int(x) for x in r["version"].split(".")], "time": time.time()}
        switch_on(b)
    except Exception as e:
        seen = {**seen, "error": f"{time.ctime()}: {e}"}
    try:
        CHECKED.write_text(json.dumps(seen), encoding="utf-8")
    except OSError:
        pass


# Adorea's own tabs in every window: [url, selected]. Firefox closes them when the add-on is replaced.
OWN_TABS = """
const p = win.WebExtensionPolicy.getByID(args[0]);
if (!p) return [];
const pre = `moz-extension://${p.mozExtensionHostname}/`, out = [];
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  for (const t of w.gBrowser.tabs) {
    const u = t.linkedBrowser.currentURI.spec;
    if (u.startsWith(pre)) out.push([u, t === w.gBrowser.selectedTab]);
  }
}
return out;
"""
REOPEN = """
const open = new Set();
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  for (const t of w.gBrowser.tabs) open.add(t.linkedBrowser.currentURI.spec);
}
let n = 0;
for (const [u, selected] of args[0]) {
  if (open.has(u)) continue;
  const t = win.gBrowser.addTrustedTab(u, { inBackground: !selected });
  if (selected) win.gBrowser.selectedTab = t;
  n++;
}
return n;
"""


def switch_on(b):
    """The kept Adorea runs in this open window now. START installs it over the running copy when
    the versions differ, and does nothing when they match. The sign-in survives: it lives in the
    browser (ifox/store.sys.mjs), not in the add-on. Firefox closes the add-on's own tabs as it
    replaces it, so they open again on the new version; a floating window is not reopened.
    Raises when the window refuses it; the kept file still runs in the next window."""
    tabs = b.call("chrome", code=OWN_TABS, args=[ADOREA_ID])
    r = b.call("chrome", code=START, args=[str(ADOREA), ADOREA_ID, None], _wait=120)
    if not r.get("ok"):
        raise ValueError(f"the new Adorea did not switch on in this window ({r.get('error')})")
    if tabs:
        b.call("chrome", code=REOPEN, args=[tabs])
    return r


def load_adorea(b, path):
    """Adorea from a file the person has (.xpi): checked, kept."""
    ADDONS.mkdir(parents=True, exist_ok=True)
    tmp = ADDONS / "adorea.loading"
    shutil.copyfile(path, tmp)
    try:
        return _take(b, tmp)
    finally:
        tmp.unlink(missing_ok=True)
