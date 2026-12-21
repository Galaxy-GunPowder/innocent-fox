"""One Windows file that installs Innocent Fox with Adorea in it: no Python, no terminal, no admin.

  python installer/build.py --addon path/to/adorea.xpi     (a signed copy, the current version)
  python installer/build.py --addon ... --setup-icon other.ico

Takes the released browser zip named by ifox/install.py (BROWSER_VERSION), the ifox package from
this folder, and the Python runtime running this script. Needs NSIS (mach bootstrap's copy).
Writes D:\\ifox\\release\\InnocentFox-Setup-<version>.exe, its .sha256, and installer/latest.json,
which installed copies read to update themselves: push it only after the .exe is on GitHub.
"""
import argparse
import compileall
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "scripts")]
from common import WORK  # noqa: E402
from release import RELEASE, addon_id  # noqa: E402

NSIS = Path(os.environ.get("IFOX_NSIS", Path.home() / ".mozbuild" / "nsis" / "makensis.exe"))
PLUGINS = WORK / "src" / "other-licenses" / "nsis" / "Plugins"      # Mozilla's: ApplicationID
STAGE = WORK / "installer"          # one folder per output file, so builds can run side by side
DOWNLOAD = "https://github.com/Galaxy-GunPowder/innocent-fox/releases/download/v{v}/{name}"

# The standard library, less what a browser launcher never loads.
NOT_LIB = {"__pycache__", "site-packages", "test", "idlelib", "tkinter", "turtledemo", "turtle.py",
           "ensurepip", "lib2to3", "pydoc_data", "venv", "msilib"}
NOT_DLL = re.compile(r"_test|_ctypes_test|_tkinter|tcl86|tk86|zlib1|_msi|winsound")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def python(to):
    """The runtime as python.org's embeddable package lays it out: python3xx.zip and a ._pth file,
    which also makes it ignore any Python, PYTHONPATH or site-packages on the person's computer."""
    base = Path(sys.base_prefix)
    tag = f"python{sys.version_info.major}{sys.version_info.minor}"
    to.mkdir(parents=True)
    for name in ("pythonw.exe", f"{tag}.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(base / name, to)
    shutil.copy2(base / "LICENSE.txt", to / "LICENSE.txt")
    for p in (base / "DLLs").iterdir():
        if p.suffix in (".pyd", ".dll") and not NOT_DLL.match(p.name):
            shutil.copy2(p, to)
    lib = to.parent / "stdlib"
    shutil.rmtree(lib, ignore_errors=True)
    shutil.copytree(base / "Lib", lib, ignore=lambda d, names: NOT_LIB & set(names))
    compileall.compile_dir(lib, quiet=2, legacy=True, optimize=0, workers=0)
    with zipfile.ZipFile(to / f"{tag}.zip", "w", zipfile.ZIP_STORED) as z:      # the installer compresses it
        for p in sorted(lib.rglob("*.pyc")):
            z.write(p, p.relative_to(lib))
    shutil.rmtree(lib)
    (to / f"{tag}._pth").write_text(f"{tag}.zip\n.\n..\\lib\n", encoding="ascii")


def stage(to, version, addon, icon):
    sys.path.insert(0, str(ROOT))
    from ifox.install import BROWSER_VERSION
    shutil.rmtree(to, ignore_errors=True)
    python(to / "python")

    src = RELEASE / f"innocent-fox-{BROWSER_VERSION}-win64.zip"
    if sha256(src) != Path(f"{src}.sha256").read_text().split()[0]:
        sys.exit(f"{src} is not the released file")
    with zipfile.ZipFile(src) as z:
        z.extractall(to / "browser")
    addons = to / "browser" / "firefox" / "addons"
    shutil.rmtree(addons, ignore_errors=True)
    addons.mkdir()
    shutil.copyfile(addon, addons / f"{addon_id(addon)}.xpi")

    pkg = to / "lib" / "ifox"
    shutil.copytree(ROOT / "ifox", pkg, ignore=shutil.ignore_patterns("__pycache__"))
    compileall.compile_dir(pkg, quiet=1, invalidation_mode=__import__("py_compile").PycInvalidationMode.UNCHECKED_HASH)
    for name in ("LICENSE", "NOTICE.md"):
        shutil.copyfile(ROOT / name, to / name)
    shutil.copyfile(HERE / "start.py", to / "start.py")
    shutil.copyfile(icon, to / "icon.ico")
    (to / "version.txt").write_text(version, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--addon", type=Path, required=True, help="the signed Adorea .xpi to ship")
    ap.add_argument("--icon", type=Path, default=ROOT / "branding" / "fox.ico", help="shortcuts and the apps list: the same as the browser's own window")
    ap.add_argument("--setup-icon", type=Path, default=ROOT / "branding" / "adorea.ico", help="the downloaded file")
    ap.add_argument("--version", help="for update tests; default: pyproject.toml's")
    ap.add_argument("--out", type=Path, help="for tests: this file, and no latest.json")
    ap.add_argument("--fast", action="store_true", help="for tests: quick compression, a larger file")
    a = ap.parse_args()
    if a.fast and not a.out:
        ap.error("--fast is for test builds: give --out")
    version = a.version or tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    out = (a.out or RELEASE / f"InnocentFox-Setup-{version}.exe").resolve()
    files = STAGE / out.stem
    stage(files, version, a.addon, a.icon)
    size = sum(p.stat().st_size for p in files.rglob("*") if p.is_file())
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(NSIS), "/V2", f"/DVERSION={version}", f"/DSTAGE={files}", f"/DOUT={out}",
                    f"/DICON={a.setup_icon.resolve()}", f"/DPLUGINS={PLUGINS}", f"/DSIZE_KB={size >> 10}",
                    *(["/DFAST"] if a.fast else []),
                    str(HERE / "setup.nsi")], check=True)
    shutil.rmtree(files)
    h = sha256(out)
    if not a.out:
        Path(f"{out}.sha256").write_text(f"{h} *{out.name}", encoding="utf-8")
        latest = {"version": version, "url": DOWNLOAD.format(v=version, name=out.name),
                  "size_bytes": out.stat().st_size, "sha256": h}
        (HERE / "latest.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
    print(f"{out}\n  {out.stat().st_size / 1e6:.1f} MB, {size / 1e6:.0f} MB installed, sha256 {h}")


if __name__ == "__main__":
    main()
