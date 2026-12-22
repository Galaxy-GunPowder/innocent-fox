"""Open Innocent Fox for use by hand: a saved profile behind a proxy, clock set to the exit.

  ifox-open --name main --proxy https://user:pass@us.decodo.com:10001
  ifox-open --name main --proxy-file decodo_proxy.txt

--proxy-file takes either a proxy URL on its first line, or the layout
"host port" / user / password on three lines (sent as https).
The login reaches the browser over the private pipe only; it is never written to the profile.

The window has a Profile button: running another profile from its sidebar
reloads the window with that profile, in the same place, with that profile's
own tabs. Stays running until the window is closed. Errors open a message box.
"""
import argparse
import ctypes
import queue
import threading
import time
import traceback
from pathlib import Path

from . import fingerprint as fp
from . import profile as pf
from . import sidebar
from .browser import PROFILES, Browser, BrowserClosed, IfoxError
from .network import Proxy, parse

LOG = PROFILES.parent / "desktop.log"
PROFILES_PANEL = "ifox-profiles"


def proxy_from_file(path):
    lines = [x.strip() for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]
    if "://" in lines[0]:
        return parse(lines[0])
    host, port = lines[0].split()
    return Proxy("https", host, int(port), lines[1], lines[2])


class Desk:
    """One window at a time; the sidebar's Run closes it and opens the next profile's."""

    def __init__(self, a, proxy):
        self.a, self.proxy = a, proxy
        self.events = queue.Queue()
        self.error = ""
        self.sessions = {}                   # add-on id -> its session storage (Adorea's sign-in), memory only

    def on_event(self, name, data):          # reading thread: hand over only
        data = data or {}
        if name == "addon-session":          # browser.ifox.store: handed back to the next window, never on disk
            self.sessions[data.get("id")] = data.get("value") or {}
            return
        self.events.put((name, data))

    def open(self, name, first, show, window):
        if window and name != pf.DEFAULT and pf.exists(name):
            sidebar.place_window(pf.load(name).folder, window)
        run = dict(front=False, timeout=90, restore=name != pf.DEFAULT)
        if first:
            # Only what was asked for: any setting given makes a run-only copy of a saved profile.
            run.update({k: v for k, v in (("place", self.a.place), ("device", self.a.device)) if v})
            if self.proxy:
                run["proxy"] = self.proxy       # this run only, as before
        b = Browser(name, addon_data=sidebar.ADDON_DATA, **run)
        b.on_event = self.on_event
        try:
            sidebar.install(b, show=show, welcome=True, session=self.sessions.get(sidebar.ADOREA_ID))
        except IfoxError:
            if not b.left(10):
                raise
            b.close()
            raise BrowserClosed("the window was closed before it was ready") from None
        # Beside the open window, never before it: a newer Adorea is fetched for the next window.
        threading.Thread(target=sidebar.update_adorea, args=(b,), daemon=True).start()
        return b

    def serve(self, b):
        """Answer the panels until the window closes (None) or a profile is to run next."""
        while b._reading.is_alive():
            try:
                panel, msg = self.events.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                req = self.answer(b, panel, msg)
            except Exception as e:                       # a bad setting, a name taken...
                target = PROFILES_PANEL if panel == "profiles" else "adorea"
                state = sidebar.profiles_state(b, error=str(e)) if panel == "profiles" else {"error": str(e)}
                sidebar.push(b, target, state)
                continue
            if req:
                return req
        return None

    def answer(self, b, panel, msg):
        do = msg.get("do")
        if panel == "profiles" and do == "state":
            sidebar.push(b, PROFILES_PANEL, sidebar.profiles_state(b, error=self.error))
            self.error = ""
        elif panel == "profiles" and do == "about":
            sidebar.push(b, PROFILES_PANEL, {**sidebar.profiles_state(b), "about": sidebar.profile_about(msg["name"])})
        elif panel == "profiles" and do == "new":
            pf.create(msg["name"])
            sidebar.push(b, PROFILES_PANEL, sidebar.profiles_state(b, select=msg["name"]))
        elif panel == "profiles" and do == "delete":
            if msg["name"] == b.profile.name:            # the page offers it only for closed profiles
                raise pf.ProfileError(f"{msg['name']} is open; run another profile first")
            pf.delete(msg["name"])
            sidebar.push(b, PROFILES_PANEL, sidebar.profiles_state(b, select=b.profile.name))
        elif panel == "profiles" and do == "run":
            name = msg["name"]
            sidebar.save_changes(name, msg.get("changes") or {})
            sidebar.push(b, PROFILES_PANEL, sidebar.profiles_state(b, busy=f"Opening {name}"))
            return {"name": name, "wipe": bool(msg.get("wipe")) and name != pf.DEFAULT}
        elif panel == "adorea" and do in ("load", "install"):
            sidebar.push(b, "adorea", {"busy": "Installing Adorea"})
            sidebar.load_adorea(b, msg["path"]) if do == "load" else sidebar.download_adorea(b)
            sidebar.push(b, "adorea", {"busy": "Adorea is in. Opening it"})      # the window reopens with it
            return {"name": b.profile.name, "wipe": False, "show": "adorea"}
        return None

    def run(self):
        a = self.a
        name, first, show, window, last = a.name, True, "", None, None
        while name:
            try:
                b = self.b = self.open(name, first, show, window)
            except BrowserClosed:                    # the person closed it already: nothing went wrong
                return
            except Exception as e:
                if last and last != name:            # back to the profile that was open
                    self.error = f"{name} did not open: {e}"
                    name, show = last, PROFILES_PANEL
                    continue
                raise
            if first and a.url != "about:blank":
                b.open(a.url)
            if b.profile.settings.get("proxy"):
                info = b.exit or {}
                LOG.write_text(f"{time.ctime()}: {b.profile.name}, exit {info.get('country')} "
                               f"{info.get('city')} {info.get('timezone')}\n")
            first = False
            req = self.serve(b)
            if req is None:                          # the person closed the window
                b.close()
                return
            window = sidebar.window_of(b)
            show = req.get("show") or PROFILES_PANEL
            sidebar.close_tabs(b, PROFILES_PANEL)
            last = b.profile.name
            b.close()
            if req["wipe"]:
                pf.load(req["name"]).wipe_history()
            name = req["name"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="main", help="saved profile: same fingerprint every start")
    ap.add_argument("--place", choices=fp.PLACES, help="no proxy: where the profile is (default US-East)")
    ap.add_argument("--device", choices=[d["name"] for d in fp.DEVICES])
    ap.add_argument("--proxy", help="proxy in any common format (see ifox/network.py)")
    ap.add_argument("--proxy-file", help="file holding the proxy (see above)")
    ap.add_argument("--url", default="about:blank")
    a = ap.parse_args()
    proxy = proxy_from_file(a.proxy_file) if a.proxy_file else (parse(a.proxy) if a.proxy else None)
    Desk(a, proxy).run()


def main_safe():
    """main(), with any error shown in a message box (no console under pythonw)."""
    try:
        main()
    except Exception as e:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(traceback.format_exc())
        ctypes.windll.user32.MessageBoxW(0, f"{type(e).__name__}: {e}\n\nDetails: {LOG}", "Innocent Fox", 0x10)


if __name__ == "__main__":
    main_safe()
