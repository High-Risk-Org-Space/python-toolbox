import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def open_in_file_explorer(path):
    """Open a local file or directory in the OS file explorer (cross-platform)."""
    target = normalize_path(path)
    if not target or not os.path.exists(target):
        raise FileNotFoundError(f"Path does not exist: {path}")

    if sys.platform.startswith("win") and hasattr(os, "startfile"):
        os.startfile(target)  # type: ignore[attr-defined]
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", target])
        return

    opener = shutil.which("xdg-open")
    if not opener:
        raise RuntimeError(f"Could not find 'xdg-open' to open {target}")
    subprocess.Popen([opener, target])

def normalize_path(p):
    if p is None:
        return None
    s = str(p).strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        s = s[1:-1]
    s = os.path.expandvars(s)
    s = os.path.expanduser(s)
    if re.match(r"^[A-Za-z]:$", s):
        s = s + os.sep
    try:
        return str(Path(s).resolve())
    except Exception:
        return str(Path(s))

def iter_files(directory, include_subfolders=True):
    d = normalize_path(directory)
    if not d or not os.path.isdir(d):
        return []
    if include_subfolders:
        for root, _, files in os.walk(d):
            for f in files:
                yield os.path.join(root, f)
    else:
        for f in os.listdir(d):
            fp = os.path.join(d, f)
            if os.path.isfile(fp):
                yield fp

