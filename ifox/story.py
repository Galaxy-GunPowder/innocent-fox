"""What a profile has been used for, for the Profiles page: its runs, the sites it visits most, its
latest pages, the tabs it had open, and how many sites keep cookies in it.

Read from copies. Firefox keeps places.sqlite and cookies.sqlite open while the profile runs, so
each is copied (with its -wal file, which holds the newest rows) into a temporary folder and read
there; the profile's own files are never opened. Nothing here leaves this computer.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import struct
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


def lz4_block(src: bytes, size: int) -> bytes:
    """One LZ4 block, decompressed (the format Firefox's .jsonlz4 files hold)."""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        run = token >> 4
        if run == 15:
            while True:
                b = src[i]
                i += 1
                run += b
                if b != 255:
                    break
        out += src[i:i + run]
        i += run
        if i >= n:
            break
        back = src[i] | (src[i + 1] << 8)
        i += 2
        match = token & 15
        if match == 15:
            while True:
                b = src[i]
                i += 1
                match += b
                if b != 255:
                    break
        match += 4
        start = len(out) - back
        for k in range(match):           # may overlap itself, so byte by byte
            out.append(out[start + k])
    return bytes(out[:size])


def mozlz4(path: Path):
    """A Firefox .jsonlz4 file as JSON, or None."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"mozLz40\0"):
        return None
    size = struct.unpack("<I", data[8:12])[0]
    try:
        return json.loads(lz4_block(data[12:], size))
    except (ValueError, IndexError):
        return None


def _copy(folder: Path, name: str, into: Path):
    src = folder / name
    if not src.exists():
        return None
    for suffix in ("", "-wal"):
        if (folder / (name + suffix)).exists():
            shutil.copyfile(folder / (name + suffix), into / (name + suffix))
    return sqlite3.connect(f"file:{into / name}?mode=ro", uri=True)


def _host(url: str) -> str:
    h = urlsplit(url).hostname or ""
    return h[4:] if h.startswith("www.") else h


def _local(host: str) -> bool:
    """This computer or a bare address: sign-in callbacks and test pages, not what a profile is for."""
    return not host or host == "localhost" or host.endswith(".localhost") or host.replace(".", "").isdigit() or ":" in host


def _when(t: float) -> str:
    d = datetime.fromtimestamp(t)
    today = datetime.now().date()
    if d.date() == today:
        return f"today {d:%H:%M}"
    if (today - d.date()).days == 1:
        return f"yesterday {d:%H:%M}"
    return f"{d.day} {d:%b} {d:%H:%M}" if d.year == today.year else f"{d.day} {d:%b %Y}"


def _seconds(text: str):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        return None


def _length(s: float) -> str:
    m = round(s / 60)
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min" if m < 600 else f"{round(m / 60)} h"


def _runs(sessions: list) -> dict:
    rows, total = [], 0.0
    for r in sessions:
        a, b = _seconds(r.get("start")), _seconds(r.get("end"))
        if a is None:
            continue
        took = (b - a) if b and b >= a else None
        total += took or 0
        where = ", ".join(v for v in (r.get("city"), r.get("country"), r.get("ip")) if v)
        rows.append({"when": _when(a), "length": _length(took) if took is not None else "running",
                     "where": where or ("this computer's connection" if "none" in str(r.get("proxy", "")) else str(r.get("proxy") or ""))})
    last = sessions[-1] if sessions else {}
    return {"count": len(rows), "total": _length(total) if total else "", "recent": rows[-4:][::-1],
            "last": _when(_seconds(last.get("start"))) if _seconds(last.get("start")) else ""}


def _history(db) -> dict:
    since = (time.time() - 90 * 86400) * 1e6
    top = db.execute("""SELECT p.url, COUNT(*) n FROM moz_historyvisits v JOIN moz_places p ON p.id = v.place_id
                        WHERE v.visit_date > ? AND p.url LIKE 'http%' GROUP BY p.id""", (since,)).fetchall()
    by_host: dict = {}
    for url, n in top:
        h = _host(url)
        if not _local(h):
            by_host[h] = by_host.get(h, 0) + n
    sites = [{"host": h, "visits": n} for h, n in sorted(by_host.items(), key=lambda x: -x[1])[:8]]
    pages, seen = [], set()
    for url, title, t in db.execute("""SELECT p.url, p.title, MAX(v.visit_date) t FROM moz_historyvisits v
                                       JOIN moz_places p ON p.id = v.place_id WHERE p.url LIKE 'http%'
                                       GROUP BY p.id ORDER BY t DESC LIMIT 30"""):
        key = (title or url)[:80]
        if key in seen or _local(_host(url)):
            continue
        seen.add(key)
        pages.append({"title": title or url, "host": _host(url), "when": _when(t / 1e6)})
        if len(pages) == 6:
            break
    return {"sites": sites, "pages": pages}


def _tabs(folder: Path) -> list:
    for f in (folder / "sessionstore-backups" / "recovery.jsonlz4", folder / "sessionstore.jsonlz4"):
        s = mozlz4(f)
        if not s:
            continue
        out = []
        for w in s.get("windows") or []:
            for t in w.get("tabs") or []:
                entries = t.get("entries") or []
                if not entries:
                    continue
                e = entries[min(max(int(t.get("index") or 1) - 1, 0), len(entries) - 1)]
                url = e.get("url") or ""
                if url.startswith("http") and not _local(_host(url)):
                    out.append({"title": e.get("title") or url, "host": _host(url)})
        return out[:8]
    return []


def about(folder, sessions: list) -> dict:
    """Everything the page shows about one profile. Any part it cannot read is left empty."""
    folder = Path(folder)
    out = {"runs": _runs(sessions or []), "sites": [], "pages": [], "tabs": [], "cookie_sites": None}
    try:
        out["tabs"] = _tabs(folder)
    except Exception:
        pass
    with tempfile.TemporaryDirectory(prefix="ifox-story-") as tmp:
        tmp = Path(tmp)
        try:
            db = _copy(folder, "places.sqlite", tmp)
            if db:
                with db:
                    out.update(_history(db))
                db.close()
        except Exception:
            pass
        try:
            db = _copy(folder, "cookies.sqlite", tmp)
            if db:
                out["cookie_sites"] = db.execute(
                    "SELECT COUNT(DISTINCT CASE WHEN substr(host,1,1)='.' THEN substr(host,2) ELSE host END) FROM moz_cookies").fetchone()[0]
                db.close()
        except Exception:
            pass
    return out
