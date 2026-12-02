"""The release zip: the packaged browser plus add-ons that ship with it, and its SHA-256.

  python scripts/build.py package
  python scripts/release.py 0.2.4 --addon path/to/adorea.xpi

Writes D:\\ifox\\release\\innocent-fox-<version>-win64.zip and .zip.sha256. Each add-on lands in
firefox/addons/<id>.xpi; the launcher keeps it in HOME/addons and runs it in windows opened by
hand (ifox/sidebar.py). Only add-ons stamped by our key run there, so an add-on must be signed.
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

from common import FIREFOX_VERSION, OBJ, WORK

RELEASE = WORK / "release"


def addon_id(xpi):
    with zipfile.ZipFile(xpi) as z:
        names = set(z.namelist())
        gecko = json.loads(z.read("manifest.json")).get("browser_specific_settings", {}).get("gecko", {})
    if "META-INF/mozilla.rsa" not in names:
        sys.exit(f"{xpi} is not signed")
    if not gecko.get("id"):
        sys.exit(f"{xpi} has no add-on id")
    return gecko["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--addon", action="append", default=[], help="a signed .xpi to ship (repeatable)")
    a = ap.parse_args()
    src = OBJ / "dist" / f"firefox-{FIREFOX_VERSION}.en-US.win64.zip"
    if not src.exists():
        sys.exit(f"{src} not found: run python scripts/build.py package first")
    RELEASE.mkdir(parents=True, exist_ok=True)
    out = RELEASE / f"innocent-fox-{a.version}-win64.zip"
    tmp = out.with_suffix(".tmp")
    shutil.copyfile(src, tmp)
    with zipfile.ZipFile(tmp, "a", zipfile.ZIP_DEFLATED) as z:
        for x in map(Path, a.addon):
            name = f"firefox/addons/{addon_id(x)}.xpi"
            z.write(x, name)
            print("  +", name, f"{x.stat().st_size >> 10} KB")
    tmp.replace(out)
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    (RELEASE / f"{out.name}.sha256").write_text(f"{h} *{out.name}", encoding="utf-8")
    print(out, f"{out.stat().st_size >> 20} MB", h)


if __name__ == "__main__":
    main()
