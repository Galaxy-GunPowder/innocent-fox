"""After a run with a proxy, does the same profile still reach the internet without one?

  python tests/proxy/run_leftover.py

Firefox copies user.js prefs into prefs.js and keeps them after user.js drops them. So a
proxy run used to leave the proxy behind, and the next plain run had no connection.
1. A saved profile runs once behind a dead proxy: the page must fail (the proxy is in force).
2. The same profile runs with no proxy: the page must load.
Headless, in a throwaway IFOX_PROFILES. The page is on this machine's LAN address, since
Firefox never sends 127.0.0.1 through a proxy. Does not cover: the agent's own proxy command.
"""
import os
import socket
import sys
import tempfile
import threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="ifox-leftover-"))
os.environ["IFOX_PROFILES"] = str(TMP / "profiles")       # before ifox is imported
sys.path.insert(0, str(HERE.parents[1]))
from ifox import Browser  # noqa: E402
from ifox.browser import IfoxError  # noqa: E402

DEAD = "socks5://127.0.0.1:9"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))           # no packet sent; picks the outgoing address
        return s.getsockname()[0]


def loads(url, **settings):
    with Browser("leftover", headless=True, match_exit=False, **settings) as b:
        try:
            b.open(url, timeout=15)
            return True
        except IfoxError:
            return False


def main():
    (TMP / "page.html").write_text("<p>ok</p>", encoding="utf-8")
    server = HTTPServer(("0.0.0.0", 0), partial(Quiet, directory=str(TMP)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://{lan_ip()}:{server.server_port}/page.html"
    fails = 0
    for label, got, want in (("plain run, new profile", loads(url), True),
                             ("run behind a dead proxy", loads(url, proxy=DEAD), False),
                             ("plain run after the proxy run", loads(url), True)):
        ok = got == want
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {label}: page {'loaded' if got else 'failed'}")
    server.shutdown()
    print("ALL CHECKS PASSED" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
