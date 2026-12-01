"""Put an Innocent Fox icon on the desktop: double-click it to browse by hand.

  ifox-shortcut                                   profile "main", this computer's connection
  ifox-shortcut --name work --proxy-file C:\\proxies\\work.txt

The icon runs `ifox-open` with the same options, with no console window.
The browser is downloaded first if it is not there yet, so the first double-click starts at once.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import install
from .browser import BROWSER

# Makes the .lnk through Windows' own shell object; the values come in through the environment.
_PS = r"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut(
  (Join-Path ([Environment]::GetFolderPath('Desktop')) ($env:IFOX_LNK_NAME + '.lnk')))
$s.TargetPath = $env:IFOX_LNK_TARGET
$s.Arguments = $env:IFOX_LNK_ARGS
$s.WorkingDirectory = $env:USERPROFILE
$s.IconLocation = $env:IFOX_LNK_ICON + ',0'
$s.Description = 'Innocent Fox, opened for browsing by hand'
$s.Save()
$s.FullName
"""


def windowless_python():
    """pythonw.exe next to this Python: the browser opens without a console window."""
    w = Path(sys.executable).with_name("pythonw.exe")
    return w if w.exists() else Path(sys.executable)


def create(name="main", proxy_file=None):
    if BROWSER == install.INSTALLED:
        install.ensure()                       # download now, with progress, not on the first double-click
    args = ["-m", "ifox.desktop", "--name", name]
    if proxy_file:
        args += ["--proxy-file", str(Path(proxy_file).resolve())]
    env = {**os.environ,
           "IFOX_LNK_NAME": "Innocent Fox" if name == "main" else f"Innocent Fox - {name}",
           "IFOX_LNK_TARGET": str(windowless_python()),
           "IFOX_LNK_ARGS": subprocess.list2cmdline(args),
           "IFOX_LNK_ICON": str(BROWSER)}
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS],
                         env=env, capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f"Could not make the shortcut: {out.stderr.strip()}")
    return Path(out.stdout.strip())


def main():
    ap = argparse.ArgumentParser(description="Put an Innocent Fox icon on the desktop.")
    ap.add_argument("--name", default="main", help="the saved profile it opens (made on first use)")
    ap.add_argument("--proxy-file", help="file holding the proxy (see ifox-open)")
    a = ap.parse_args()
    print(f"Desktop shortcut made: {create(a.name, a.proxy_file)}")


if __name__ == "__main__":
    main()
