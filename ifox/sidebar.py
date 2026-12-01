"""Toolbar buttons and their pages for a person using Innocent Fox by hand.

Welcome: a page in front each time Innocent Fox is launched by hand, saying what
the two buttons do. Scripted Browser() runs never get it.
Profile: a page in its own tab. Pick a profile, change its settings, run it
(the window reloads with that profile), make a new one, wipe one's history.
It is a tab, not a sidebar, so the page beside it keeps its full width.
Adorea (the "A" button): a sidebar, since it works beside the job page. The
Adorea pack's panel when the pack is installed, otherwise a short introduction
with Load and Download.

The pages are chrome:// pages registered while the browser runs (ui/setup.js):
websites can't load or see them. A panel sends {"event": name, "data": ...}
over the agent pipe; Python answers by pushing new state into the page.
Profiles live here in Python, so the browser never reads a profile file.
"""
import json
import shutil
import zipfile
from pathlib import Path

from . import fingerprint as fp
from . import profile as pf
from . import versions
from .install import HOME
from .network import parse

UI = Path(__file__).with_name("ui")
PACKS = HOME / "packs"
# The Adorea pack alone (a .zip), never a second browser. Not served yet.
ADOREA_PACK_URL = "https://adorea.lientertainment.site/pack/adorea.zip"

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

def adorea_panel():
    """The Adorea pack's panel if installed, else the introduction."""
    pack = PACKS / "adorea"
    spec = pack / "pack.json"
    if spec.exists():
        info = json.loads(spec.read_text(encoding="utf-8"))
        return {"id": "adorea", "label": "Adorea", "heading": "Adorea", "tooltip": "Adorea",
                "folder": pack.as_uri() + "/", "page": info["page"], "icon": info["icon"],
                "bare": bool(info.get("bare")), "tab": bool(info.get("tab"))}
    return {"id": "adorea", "label": "Adorea", "heading": "Adorea", "tooltip": "Adorea: fills job applications for you",
            "folder": (UI / "adorea").as_uri() + "/", "page": "intro.html", "icon": "a.png"}


def panels():
    return [
        {"id": "ifox-profiles", "label": "Profile", "heading": "Profiles", "tooltip": "Profiles: run another profile, change settings",
         "folder": UI.as_uri() + "/", "page": "profiles.html", "icon": "icon.svg", "tab": True},
        adorea_panel(),
    ]


# A pack's start hook: its module's start(kept), once its folder is registered.
START = """
const B = win.ChromeUtils.importESModule(args[0]);
return await B.start(args[1]);
"""


#: The welcome page: in front each time the browser is launched by hand, a profile switch included.
WELCOME = "chrome://ifox-profiles/content/welcome.html"


def install(b, show="", kept=None, welcome=False):
    """Add the buttons and panels to browser b; show = a panel id to open now.
    kept = what the Adorea pack asked to keep from the last window (its sign-in), if any.
    welcome = open the welcome page in front (every launch by hand)."""
    placed = b.call("chrome", code=(UI / "setup.js").read_text(encoding="utf-8"),
                    args=[panels(), show, WELCOME if welcome else ""])
    spec = PACKS / "adorea" / "pack.json"
    if spec.exists():
        start = json.loads(spec.read_text(encoding="utf-8")).get("start")
        if start:
            b.call("chrome", code=START, args=[start, kept])
    return placed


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


# Adorea pack

def download_pack():
    """Fetch the Adorea pack from our server and install it (load_pack)."""
    import tempfile
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(ADOREA_PACK_URL, timeout=60) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ValueError("The Adorea download isn't available yet; load a pack file instead") from None
        raise ValueError(f"Adorea download failed: the server answered {e.code}") from None
    except OSError as e:
        raise ValueError(f"Adorea download failed: {e}") from None
    if not data.startswith(b"PK"):       # a web page (the site answers unknown paths), not a pack
        raise ValueError("The Adorea download isn't available yet; load a pack file instead")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "adorea.zip"
        path.write_bytes(data)
        return load_pack(path)


def load_pack(path):
    """Install an Adorea pack (a .zip with pack.json at its root). Takes effect when the window reloads.
    Not signed yet: build list 11.0 adds the signature check before packs ship."""
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if "pack.json" not in names:
            raise ValueError(f"{path.name} is not an Adorea pack: it has no pack.json")
        if any(n.startswith(("/", "\\")) or ".." in Path(n).parts for n in names):
            raise ValueError(f"{path.name} has unsafe file names")
        info = json.loads(z.read("pack.json"))
        if info.get("id") != "adorea" or not info.get("page") or not info.get("icon"):
            raise ValueError(f"{path.name}: pack.json needs id \"adorea\", page and icon")
        dest = PACKS / "adorea"
        tmp = PACKS / "adorea.new"
        shutil.rmtree(tmp, ignore_errors=True)
        z.extractall(tmp)
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    return info
