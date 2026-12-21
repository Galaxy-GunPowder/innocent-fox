"""Browser, Tab and Frame: drive Innocent Fox from Python over the private pipe.

    from ifox import Browser
    with Browser("alice", proxy="https://user:pass@us.decodo.com:10001") as b:
        tab = b.open("https://example.com/signup")
        tab.type("#email", "a@example.com")
        tab.click("text=Create account")

Selectors: CSS, text=Sign up, text="Exact text", and "a >> b" to step into
an iframe or shadow root. Every call waits for its element; nothing to switch.
"""
import atexit
import base64
import itertools
import json
import os
import random
import shutil
import subprocess
import threading
import traceback
import time
import weakref
from pathlib import Path

from . import fingerprint as fp
from . import human
from .network import agent_args, direct_prefs, proxy_prefs
from .pipe import PipePair
from . import profile as pf
from . import install
from . import versions
from .install import HOME, INSTALLED
from .winjob import Job

# Where the browser and the saved profiles live: the env vars if set, else the
# dev build on the build machine, else %LOCALAPPDATA%, downloaded there on first use.
_DEV = Path(r"D:\ifox\obj\dist\bin\firefox.exe")
# The dev build only when it is complete: a stopped build leaves firefox.exe without xul.dll.
BROWSER = Path(os.environ.get("IFOX_BROWSER") or
               (_DEV if (_DEV.parent / "xul.dll").exists() else INSTALLED))
PROFILES = pf.ROOT

# Mouse and keyboard actions run inside the browser (ifox/act/act.sys.mjs), the one source
# for scripts and extensions alike. Its folder is registered as chrome://ifox-act/ for this run
# only: websites can't load or see it.
ACT = Path(__file__).resolve().parent / "act"
ACT_REGISTER_JS = r"""
const [folder] = args;
const CU = typeof ChromeUtils !== "undefined" ? ChromeUtils : win.ChromeUtils;
const aom = Components.classes["@mozilla.org/addons/addon-manager-startup;1"]
  .getService(Components.interfaces.amIAddonManagerStartup);
const agent = CU.importESModule("resource://gre/modules/IfoxAgent.sys.mjs").IfoxAgentFactory();
agent.ifoxChrome ??= new Map();
if (!agent.ifoxChrome.has("ifox-act")) {
  agent.ifoxChrome.set("ifox-act", aom.registerChrome(Services.io.newURI(folder + "manifest.json"),
                                                      [["content", "ifox-act", folder]]));
}
return true;
"""
ACT_JS = r"""
const CU = typeof ChromeUtils !== "undefined" ? ChromeUtils : win.ChromeUtils;
const { act } = CU.importESModule("chrome://ifox-act/content/act.sys.mjs");
return await act.run(args[0], args[1]);
"""

# The fox at the top left, in the strip Firefox leaves empty before the first tab. Firefox drops
# that strip in a maximized window; ours stays. Part of the window, not the page: pages can't see it.
FOX = Path(__file__).resolve().parent / "ui" / "fox.png"       # branding/fox-1024.png cut round, 72 px
BRAND_JS = r"""
const [fox] = args;
const SPACER = '#TabsToolbar > .titlebar-spacer[type="pre-tabs"]';
const CSS = `
  ${SPACER} { background: url("data:image/png;base64,${fox}") center / 24px no-repeat; }
  :root[customtitlebar][sizemode="maximized"]:not([popup-window], [taskbartab], [mini-window])
    #toolbar-menubar[autohide] ~ ${SPACER} { display: flex !important; }`;
const brand = w => w.windowUtils.loadSheetUsingURIString("data:text/css," + encodeURIComponent(CSS),
                                                        w.windowUtils.AUTHOR_SHEET);
for (const w of Services.wm.getEnumerator("navigator:browser")) brand(w);
Services.obs.addObserver(w => brand(w), "browser-delayed-startup-finished");
return true;
"""

# Profile housekeeping only: none of these change what a page can see.
QUIET = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "browser.startup.page": 0,
    # Firefox's own profile switcher starts plain Firefox profiles itself, outside the launcher:
    # no fingerprint, no proxy, the real IP. Innocent Fox's Profile button replaces it.
    "browser.profiles.enabled": False,
    # Nor does it put "Innocent Fox Private Browsing" in the Start menu: same reason, and nothing removes it.
    "browser.privacySegmentation.createdShortcut": True,
    "datareporting.policy.dataSubmissionEnabled": False,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    # Background calls no page can see. Stock Firefox makes 33 on an idle blank
    # tab (ads, weather, region lookup, update checks). Off here.
    # Kept on purpose, because pages can tell: media plug-ins (OpenH264,
    # Widevine), push, Safe Browsing, tracker lists, remote settings.
    "browser.startup.homepage": "about:blank",
    "browser.newtabpage.enabled": False,
    "browser.newtabpage.activity-stream.feeds.topsites": False,
    "browser.newtabpage.activity-stream.showSponsored": False,
    "browser.newtabpage.activity-stream.showSponsoredTopSites": False,
    "browser.newtabpage.activity-stream.feeds.section.topstories": False,
    "browser.newtabpage.activity-stream.discoverystream.enabled": False,
    "browser.newtabpage.activity-stream.showWeather": False,
    "browser.newtabpage.activity-stream.system.showWeather": False,
    "browser.newtabpage.activity-stream.telemetry": False,
    "browser.topsites.contile.enabled": False,
    "browser.urlbar.quicksuggest.enabled": False,
    "browser.urlbar.suggest.quicksuggest.sponsored": False,
    "browser.urlbar.suggest.quicksuggest.nonsponsored": False,
    "browser.search.suggest.enabled": False,
    "browser.urlbar.speculativeConnect.enabled": False,
    "browser.places.speculativeConnect.enabled": False,
    "browser.region.update.enabled": False,         # IP-based region lookup
    "browser.region.network.url": "",
    "network.captive-portal-service.enabled": False,
    "network.connectivity-service.enabled": False,  # example.org, ipv4only.arpa
    "network.trr.mode": 5,                           # no DoH probes; DNS as before
    "app.update.auto": False,
    "extensions.update.enabled": False,
    "extensions.systemAddon.update.enabled": False,
    "extensions.getAddons.cache.enabled": False,
    "extensions.htmlaboutaddons.recommendations.enabled": False,
    "app.normandy.enabled": False,                   # studies can change prefs
    "app.shield.optoutstudies.enabled": False,
    "messaging-system.rsexperimentloader.enabled": False,
    "datareporting.healthreport.uploadEnabled": False,
    "toolkit.telemetry.enabled": False,
    "browser.discovery.enabled": False,
    "browser.tabs.crashReporting.sendReport": False,
    # Firefox's own form suggestions are off: its list of earlier entries, its saved addresses
    # and cards, and filling logins in by itself. They pop up over a page's own suggestion lists
    # (an address autocomplete) and take the arrow keys and Enter meant for them. Drawn by the
    # browser, not the page, so pages can't tell.
    "browser.formfill.enable": False,
    "extensions.formautofill.addresses.supported": "off",
    "extensions.formautofill.addresses.enabled": False,
    "extensions.formautofill.creditCards.supported": "off",
    "extensions.formautofill.creditCards.enabled": False,
    "signon.autofillForms": False,
}

# A driven window is often behind other windows. Firefox then reports the page
# hidden and unfocused, and a page that gets typing while hidden and unfocused
# has no real user. These stock prefs make it behave as the front window.
# Lighter and faster, where no page can tell (build list 12.3 to 12.5). Kept on purpose, since
# pages can tell: the back-forward cache, JIT, workers, WebGL, fonts, prefetching.
PERF = {
    "dom.ipc.processPrelaunch.enabled": False,      # no spare content process kept running
    "browser.newtab.preload": False,                # no hidden new-tab page loaded ahead
    "browser.ml.enable": False,                     # Firefox's local AI models
    "browser.ml.chat.enabled": False,
    "browser.ml.linkPreview.enabled": False,
    "browser.tabs.groups.smart.enabled": False,
    "browser.translations.automaticallyPopup": False,
}

FRONT = {
    "focusmanager.testmode": True,
    "widget.windows.window_occlusion_tracking.enabled": False,
    # Never take the foreground from the program you are using; pages can't tell.
    "ifox.window.noActivate": True,
}


class IfoxError(RuntimeError):
    pass


class BrowserClosed(IfoxError):
    """The browser quit by itself while it was starting: a person closed its window."""


class LoadError(IfoxError):
    """A page that did not load (Firefox showed its error page)."""

    def __init__(self, name, url):
        super().__init__(f"{url}: {name}")
        self.name, self.url = name, url


# Firefox network error codes (xpcom/base/ErrorList.py, module NETWORK).
LOAD_ERRORS = {
    0x804B000D: "connection refused",
    0x804B000E: "timed out",
    0x804B0010: "offline",
    0x804B0014: "connection reset",
    0x804B001E: "host not found",
    0x804B002A: "proxy host not found",
    0x804B0047: "connection interrupted",
    0x804B0048: "proxy refused the connection",
}
ABORTED = 0x804B0002  # replaced by another navigation (a redirect): not an error


def _loaded(reply, url):
    status = (reply or {}).get("status", 0) & 0xFFFFFFFF
    if status and status != ABORTED:
        raise LoadError(LOAD_ERRORS.get(status, f"error 0x{status:08X}"), url)
    return reply


def resolve(binary=BROWSER):
    """firefox.exe for this run: the installed one is downloaded the first time."""
    if Path(binary) == INSTALLED:
        try:
            return install.ensure()
        except RuntimeError as e:
            raise IfoxError(str(e)) from None
    if not Path(binary).exists():
        raise IfoxError(f"Innocent Fox not found at {binary} (set IFOX_BROWSER, or leave binary out)")
    return Path(binary)


#: Add-ons for use by hand (Adorea), one file each, named <id>.xpi: Innocent Fox keeps the one copy
#: here and every profile runs it from this file (ifox/sidebar.py). Scripted runs keep them off.
HAND_ADDONS = HOME / "addons"


def hand_addon_ids():
    return sorted(p.stem for p in HAND_ADDONS.glob("*.xpi")) if HAND_ADDONS.is_dir() else []


# A scripted run of a profile also used by hand: its hand add-ons stay off.
ADDONS_OFF = """
const { AddonManager } = win.ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
for (const id of args[0]) {
  const a = await AddonManager.getAddonByID(id);
  if (a && a.isActive) await a.disable();
}
return null;
"""


def _user_js(prefs):
    return "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())


_open = weakref.WeakSet()


@atexit.register
def _close_all():
    """A script that never called close() still quits its browsers cleanly."""
    for b in list(_open):
        b.close()


class Browser:
    def __init__(self, profile=None, *, stock=False, hidden=False, front=True, headless=False,
                 timeout=60, match_exit=True, binary=BROWSER, args=(), place=None, restore=False,
                 addon_data=None, **settings):
        """profile: a saved profile's name or a profile.Profile; None or "default" =
            the built-in default (random device and seed every use, real GPU, deleted on close).
        settings: any of profile.DEFAULTS (proxy, timezone, langs, device, cores, ...).
            No profile: they set this browser. A name not made yet: the profile is
            created with them. An existing profile: they apply to this run only.

        Run options (never saved):
        stock: no fingerprint changes at all, exactly Firefox 160 on this machine.
        hidden: the window opens on a desktop of its own (ifox_hidden), so it never
            shows and can never take the foreground; Firefox is told it is raised and
            uncovered. The GPU is not available there (measured 2026-11-26: no WebGL,
            WebRender (Software)), so it is for local work such as the replay lab,
            never for real sites. headless: no window at all.
        front: act as the front window even when covered (for driving). A browser
            a person uses by hand passes False and keeps stock focus behaviour.
        match_exit: with a proxy, ask where traffic leaves (through the proxy, no
            page opened). b.exit holds the answer (ip, country, city, timezone).
        args: extra command-line flags.
        restore: reopen the tabs this profile had open when it last closed (use by hand).
        addon_data: a folder: use by hand. Hand add-ons (Adorea, HAND_ADDONS) keep their data
            there, the same for every profile (browser.ifox.store). Left out (every scripted
            run), they are switched off.

        The browser ends with this Python process, however it ends."""
        binary = resolve(binary)
        if place:      # older form: languages, and the clock when there is no proxy
            settings.setdefault("langs", fp.PLACES[place]["langs"])
            if not settings.get("proxy"):
                settings.setdefault("timezone", fp.PLACES[place]["tz"])
        if isinstance(profile, pf.Profile) and profile.temp:
            p = pf.default(**{**profile.settings, **settings})     # new random device every use
        elif isinstance(profile, pf.Profile):
            p = profile.for_run(**settings)
        elif profile is None or profile == pf.DEFAULT:
            p = pf.default(**settings)
        elif isinstance(profile, str):
            p = pf.load(profile).for_run(**settings) if pf.exists(profile) else pf.create(profile, **settings)
        else:
            raise TypeError("profile is a name, a profile.Profile, or None")
        self.profile, self.folder, self._closed = p, p.folder, False
        self.restore = restore
        self.addon_data = addon_data
        self.stock = stock
        self.folder.mkdir(parents=True, exist_ok=True)
        s = p.settings
        proxy = s["proxy"]
        self.timezone = s["timezone"] if s["timezone"] != "auto" else ""
        self.langs = p.fingerprint.langs
        # The user agent names the version of the browser actually launched, so a profile
        # moved between a 160 and a 159 build never claims the wrong one.
        self.version = fp.browser_version(binary)
        # A profile's "version" makes this build show pages an older Firefox (ifox/versions.json).
        # stock runs show the build exactly as it is, whatever the profile says.
        self.shows = f"{s['version']}.0" if s.get("version") and not stock else self.version
        try:
            shown = versions.prefs(self.shows, self.version)
        except ValueError as e:
            raise IfoxError(str(e)) from None
        p.fingerprint.user_agent = fp.user_agent(self.shows)
        self.typist = human.Typist(p.fingerprint.seed)      # this profile's typing, the same every run
        fingerprint = None if stock else p.fingerprint
        page = versions.merge(fp.prefs(fingerprint, hidden) if fingerprint else {}, shown)
        all_prefs = {**QUIET, **({"browser.startup.page": 3} if restore else {}),
                     **PERF, **(FRONT if front else {}), **page,
                     **(proxy_prefs(proxy) if proxy else direct_prefs()),
                     "ifox.typist": json.dumps(self.typist.spec()),
                     **({"ifox.addon_data": str(addon_data)} if addon_data else {}), **s["prefs"]}
        # Rewritten on every start, so a pref changed in the code reaches old profiles too.
        (self.folder / "user.js").write_text(_user_js(all_prefs), encoding="utf-8")

        self._ids = itertools.count(1)
        self._waiting = {}
        # Called with (name, data) for messages the browser sends unasked, on the reading
        # thread: it must return quickly (hand the work to another thread).
        self.on_event = None
        self._lock = threading.Lock()
        self.rng = random.Random()
        self.pipe = PipePair()
        self.job = Job()
        # -wait-for-browser: stock flag that keeps firefox.exe running until the
        # browser quits, instead of handing off to a second process and exiting.
        self.binary = Path(binary)
        self.proc = self.job.start([str(binary), "-wait-for-browser", "-no-remote", "-profile", str(self.folder),
                                    "-ifox-pipe", self.pipe.name, *(["-headless"] if headless else []), *args],
                                   desktop="ifox_hidden" if hidden else None)
        _open.add(self)
        try:
            self._start(proxy, match_exit and not stock, timeout)
        except BaseException as e:
            left = isinstance(e, IfoxError) and self.left(3)
            self.close()
            if left:
                raise BrowserClosed("the browser was closed while it was starting") from None
            raise

    def _start(self, proxy, match_exit, timeout):
        connect = threading.Thread(target=self.pipe.connect, daemon=True)
        connect.start()
        connect.join(timeout)
        if connect.is_alive():
            raise IfoxError(f"the browser never opened the pipe within {timeout} s; is {self.binary} an Innocent Fox build?")
        self._reading = threading.Thread(target=self._reader, daemon=True)
        self._reading.start()
        hello = self.call("hello", _wait=timeout)
        self.call("chrome", code=ACT_REGISTER_JS, args=[ACT.as_uri() + "/"])
        if not self.stock:                  # stock: exactly Firefox, to compare with
            self.call("chrome", code=BRAND_JS, args=[base64.b64encode(FOX.read_bytes()).decode()])
        if not self.addon_data and (ids := hand_addon_ids()):
            self.call("chrome", code=ADDONS_OFF, args=[ids])
        if proxy and agent_args(proxy):
            self.call("proxy", **agent_args(proxy))
        self.exit = None
        p = self.profile
        if proxy and match_exit:
            try:
                self.exit = self.call("exitinfo", _wait=60)
            except IfoxError as e:
                raise IfoxError(f"no internet through the proxy ({e})") from None
            if p.settings["timezone"] == "auto" and self.exit.get("timezone"):
                self.timezone = self.exit["timezone"]
                self.set_prefs(**{"ifox.timezone": self.timezone})
            if p.settings["langs"] == "auto" and self.exit.get("country"):
                self.langs = fp.langs_for(self.exit["country"])
                self.set_prefs(**{"intl.accept_languages": ", ".join(self.langs)})
                p.settings["langs"] = p.fingerprint.langs = self.langs      # fixed from now on
                p.save()
        x = pf.parse(proxy) if isinstance(proxy, str) else proxy
        self._session = p.log_session({
            "start": time.strftime("%Y-%m-%d %H:%M:%S"), "end": None,
            "proxy": f"{x.scheme}://{x.host}:{x.port}" if x else "none (this computer's connection)",
            **({k: self.exit.get(k) for k in ("ip", "country", "region", "city", "timezone", "org")}
               if self.exit else {}),
            "clock": self.timezone or "this computer's", "langs": self.langs,
        })
        self.version = hello["version"]
        self.tab = Tab(self, hello["tab"])
        # The start tab is still blank and unused. With restore, Firefox replaces it with the
        # profile's last tabs (or a chrome:// blank tab), so open() uses a new tab instead.
        self._fresh = not self.restore

    def left(self, seconds):
        """True if the browser quits by itself, cleanly, within this time: closed, not crashed."""
        reading = getattr(self, "_reading", None)
        if not reading:
            return False
        reading.join(seconds)
        try:
            return not reading.is_alive() and self.proc.wait(seconds) == 0
        except subprocess.TimeoutExpired:
            return False

    # Plumbing

    def _reader(self):
        buf = b""
        while True:
            chunk = self.pipe.read()
            if not chunk:
                break
            buf += chunk
            *lines, buf = buf.split(b"\n")
            for line in lines:
                msg = json.loads(line)
                if "event" in msg:          # sent by the browser itself, e.g. a sidebar button
                    if self.on_event:
                        try:
                            self.on_event(msg["event"], msg.get("data"))
                        except Exception:
                            traceback.print_exc()
                    continue
                slot = self._waiting.pop(msg.get("id"), None)
                if slot:
                    slot[1].append(msg)
                    slot[0].set()
        for done, box in list(self._waiting.values()):
            box.append({"ok": False, "error": "browser closed"})
            done.set()

    def call(self, verb, _wait=120, **args):
        msg_id = next(self._ids)
        done, box = threading.Event(), []
        self._waiting[msg_id] = (done, box)
        line = json.dumps({"id": msg_id, "do": verb, "args": args}).encode() + b"\n"
        with self._lock:
            self.pipe.write(line)
        if not done.wait(_wait):
            self._waiting.pop(msg_id, None)
            raise IfoxError(f"{verb}: no answer after {_wait} s")
        reply = box[0]
        if not reply["ok"]:
            raise IfoxError(f"{verb}: {reply['error']}")
        return reply["value"]

    # Tabs

    def open(self, url="about:blank", timeout=30):
        """A page in a new tab (the blank start tab is used first)."""
        if self._fresh:
            self._fresh = False
            if url != "about:blank":
                self.tab.goto(url, timeout)
            return self.tab
        r = self.call("open", _wait=timeout + 5, url=url, timeout=int(timeout * 1000))
        _loaded(r, url)
        return Tab(self, r["tab"])

    def tabs(self):
        return [Tab(self, t["tab"]) for t in self.call("tabs")]

    def set_prefs(self, **prefs):
        """Change prefs live, e.g. set_prefs(**{"ifox.hardwareConcurrency": 8})."""
        self.call("prefs", set=prefs)

    # Input

    def move(self, x, y, tab=None, width=20):
        """The mouse along a person's path to x, y (window CSS px)."""
        self.act("move", tab=tab, x=x, y=y, width=width)

    def act(self, verb, _wait=180, **args):
        """One action of ifox/act/act.sys.mjs, run inside the browser."""
        try:
            return self.call("chrome", _wait=_wait, code=ACT_JS, args=[verb, args])
        except IfoxError as e:
            raise IfoxError(str(e).replace("chrome: ", f"{verb}: ", 1)) from None

    # Lifetime

    def wait_closed(self):
        """Block until the browser quits (a person closed the last window)."""
        self._reading.join()

    def close(self):
        """Quit cleanly (the profile saves cookies and history), then make sure
        nothing is left: every process the browser started ends with it."""
        if self._closed:
            return
        self._closed = True
        _open.discard(self)
        if getattr(self, "_session", None) is not None and not self.profile.temp:
            self.profile.end_session(self._session, time.strftime("%Y-%m-%d %H:%M:%S"))
        try:
            reading = getattr(self, "_reading", None)
            if reading and reading.is_alive():
                self.call("quit", _wait=5)
            self.proc.wait(15)
        except Exception:
            pass
        self.job.kill()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            pass
        self.job.close()
        self.pipe.close()
        if self.profile.temp:
            shutil.rmtree(self.folder, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Tab:
    """A tab. Stays valid across navigations; every call names this tab."""

    def __init__(self, browser, tab_id, prefix=None):
        self.b, self.id, self.prefix = browser, tab_id, prefix

    def __repr__(self):
        return f"<Tab {self.id}{' ' + self.prefix if self.prefix else ''}>"

    def _sel(self, sel):
        return f"{self.prefix} >> {sel}" if self.prefix else sel

    def frame(self, sel):
        """The same API inside an iframe, any origin."""
        return Frame(self.b, self.id, self._sel(sel))

    # Pages

    def goto(self, url, timeout=30):
        """Load url; raises LoadError when Firefox can't (host not found, refused, ...)."""
        return _loaded(self.b.call("goto", _wait=timeout + 5, tab=self.id, url=url,
                                   timeout=int(timeout * 1000)), url)

    def back(self, timeout=30):
        return _loaded(self.b.call("back", _wait=timeout + 5, tab=self.id,
                                   timeout=int(timeout * 1000)), "back")

    def reload(self, timeout=30):
        return _loaded(self.b.call("reload", _wait=timeout + 5, tab=self.id,
                                   timeout=int(timeout * 1000)), "reload")

    def select(self):
        self.b.call("select", tab=self.id)

    def close(self):
        self.b.call("close", tab=self.id)

    @property
    def info(self):
        return next(t for t in self.b.call("tabs") if t["tab"] == self.id)

    @property
    def url(self):
        return self.info["url"]

    @property
    def title(self):
        return self.info["title"]

    # Reading

    def find(self, sel, timeout=10, wait=True):
        """Where the element is (window CSS px), whether it is visible, its text."""
        return self.b.call("find", _wait=timeout + 5, tab=self.id, sel=self._sel(sel),
                           timeout=int(timeout * 1000), wait=wait)

    def wait(self, sel, timeout=10):
        return self.find(sel, timeout)

    def exists(self, sel):
        return self.find(sel, wait=False)["found"]

    def text(self, sel, timeout=10):
        """The element's whole visible text."""
        t = self.find(sel, timeout)["text"]
        if len(t) >= 300 and " >> " not in sel and not sel.startswith("text="):
            # find() keeps 300 characters; read the rest from the sandbox.
            full = self.js("const e = document.querySelector(arguments[0]);"
                           "return e ? (e.innerText ?? e.textContent ?? '').trim() : null;", sel)
            if full:
                return full
        return t

    def js(self, code, *args):
        """Runs code as a function body in a private scope over the page.
        `return` gives a value back; page variables are on window.wrappedJSObject."""
        return self.b.call("js", tab=self.id, frame=self.prefix, code=code, args=list(args))

    def seen(self):
        """What this page can read about the browser (read from a private sandbox)."""
        return self.js(SEEN_JS)

    def check(self):
        """What the page sees next to what the profile says, value by value.
        print() it for a table; .ok is False when anything differs."""
        b, page = self.b, self.seen()
        f = None if b.stock else b.profile.fingerprint
        want = {"cookies": None}
        if f:
            want.update({
                "timezone": b.timezone or None,       # None: this computer's clock, nothing to compare
                "langs": ", ".join(b.langs),
                "cores": f.cores,
                "screen": f"{round(f.screen[0] / f.dpr)}x{round(f.screen[1] / f.dpr)}",
                "dpr": f.dpr,
                "touch": 0 if not f.extra.get("touch") else None,   # Firefox rounds other counts itself
                "gpu": f.gpu[1] if f.gpu_mode == "fake" else None,
                "user_agent": f.user_agent,
                "webdriver": False,
            })
        rows = {}
        for k, v in page.items():
            exp = want.get(k)
            if exp is None:
                ok = None
            elif k == "dpr":
                ok = abs(v - exp) < 0.001
            elif k == "gpu":
                # Stock Firefox shortens GPU names for every user (dom/canvas/SanitizeRenderer.cpp),
                # e.g. GTX 1660 SUPER -> GTX 980, so only the maker must match.
                ok = bool(v) and v.split(",")[0] == exp.split(",")[0]
            else:
                ok = v == exp
            rows[k] = {"page": v, "profile": exp, "ok": ok}
        return Check(rows)

    def shot(self, path=None):
        data = base64.b64decode(self.b.call("shot", tab=self.id).split(",", 1)[1])
        if path:
            Path(path).write_bytes(data)
        return data

    # Acting

    def hover(self, sel, timeout=10):
        """Scrolls sel into view like a person, then moves the mouse onto it. Returns where it is."""
        return self.b.act("hover", _wait=timeout + 180, tab=self.id, sel=self._sel(sel), timeout=timeout)

    def click(self, sel, timeout=10, button=0, clicks=1):
        return self.b.act("click", _wait=timeout + 180, tab=self.id, sel=self._sel(sel), timeout=timeout,
                          button=button, clicks=clicks)

    def upload(self, sel, paths, timeout=10):
        """Chooses files for a file input the way a person does: clicks `sel` (the input, or the
        button that opens it), and the file dialog answers with `paths` at once. The page gets an
        ordinary user choice (the browser reads the file, change and input events fire).
        Raises IfoxError if no file dialog opened."""
        paths = [str(Path(p).resolve()) for p in ([paths] if isinstance(paths, (str, Path)) else paths)]
        for p in paths:
            if not Path(p).is_file():
                raise IfoxError(f"upload: no file {p}")
        self.b.act("upload", _wait=2 * timeout + 180, tab=self.id, sel=self._sel(sel), paths=paths, timeout=timeout)
        return paths

    def press(self, combo):
        """A key or chord: "Enter", "Tab", "Control+a", "Shift+Tab"."""
        self.b.act("press", tab=self.id, combo=combo)

    def type(self, sel, text, clear=False, timeout=10, speed=None, mistakes=0.0, paste=False):
        """Clicks the field (sel=None: whatever has focus), then types `text` like a person, key by key.

        speed     None: this profile's own speed (the same every run of a saved profile);
                  a number: words a minute, such as 40 or 90; "instant": no pauses at all
        mistakes  share of letters typed wrong and fixed with Backspace, such as 0.03
        paste     True: put the text on the clipboard and press Control+V, as people do with
                  long text. Your clipboard's text comes back afterwards.
        """
        self.b.act("type", _wait=timeout + 180 + 2 * len(text), tab=self.id,
                   sel=None if sel is None else self._sel(sel), text=text, clear=clear, timeout=timeout,
                   speed=speed, mistakes=mistakes, paste=paste, typist=self.b.typist.spec())


    def fill(self, sel, value, timeout=10, speed=None, suggest=True):
        """Puts `value` in a text field like a person: clicks in, clears it, types it at this
        profile's speed. A field that shows suggestions as it is typed into (an address
        autocomplete, a city, a school) gets the matching suggestion picked; a date field gets
        its digits in the order it paints them. suggest=False: type only.
        Returns {"matched", "value_after", "picked", "options", "note"}."""
        return self.b.act("fill", _wait=timeout + 180 + 2 * len(str(value)), tab=self.id, frame=self.prefix,
                          sel=sel, value=str(value), timeout=timeout, speed=speed, suggest=suggest,
                          typist=self.b.typist.spec())

    def choose(self, sel, value, timeout=10):
        """Picks `value` in a dropdown: a native <select> by keyboard, a custom one (react-select and
        the like) by opening it, typing a filter when the list is long, and clicking the row.
        Other words for the same answer go after a |: "United States|USA".
        Returns {"matched", "value_after", "picked", "options", "note"}."""
        return self.b.act("select", _wait=timeout + 180, tab=self.id, frame=self.prefix, sel=sel,
                          value=str(value), timeout=timeout, typist=self.b.typist.spec())

    def value(self, sel):
        """The value a control holds, as a person reads it: a select's option text, a radio
        group's chosen label, a custom dropdown's committed choice."""
        return self.b.act("value", tab=self.id, frame=self.prefix, sel=sel)

    def turn(self, acts, keep_going=False):
        """A whole list of actions in one call, run by the browser one after another with no
        round trip in between: [{"verb": "fill", "sel": "#city", "value": "Hue"},
        {"verb": "select", "sel": "#country", "value": "Vietnam"}, {"verb": "click", "sel": "#next"}].
        A failed act stops the rest unless keep_going.
        Returns {"done": all ok, "results": [one result per act, with "ok" and "ms"]}."""
        return self.b.act("turn", _wait=240 + 60 * len(acts), tab=self.id, frame=self.prefix,
                          acts=list(acts), keep_going=keep_going, typist=self.b.typist.spec())


SEEN_JS = """
const gl = document.createElement("canvas").getContext("webgl");
const dbg = gl && gl.getExtension("WEBGL_debug_renderer_info");
return {
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  langs: navigator.languages.join(", "),
  cores: navigator.hardwareConcurrency,
  screen: screen.width + "x" + screen.height,
  dpr: devicePixelRatio,
  touch: navigator.maxTouchPoints,
  gpu: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : null,
  user_agent: navigator.userAgent,
  webdriver: navigator.webdriver,
  cookies: document.cookie ? document.cookie.split("; ").length : 0,
};"""


class Check(dict):
    """tab.check() result: {value: {"page": ..., "profile": ..., "ok": True/False/None}}."""

    @property
    def ok(self):
        return all(r["ok"] is not False for r in self.values())

    def __str__(self):
        mark = {True: "ok", False: "DIFFERENT", None: ""}
        lines = [f"  {k:11} {str(r['page'])[:60]:60}  {mark[r['ok']]}"
                 + (f"  profile: {r['profile']}" if r["ok"] is False else "") for k, r in self.items()]
        return "\n".join(lines + [f"  {'all match' if self.ok else 'MISMATCH'}"])


class Frame(Tab):
    """A tab seen through one iframe: same methods, selectors start inside it."""

    def __repr__(self):
        return f"<Frame {self.prefix} in tab {self.id}>"
