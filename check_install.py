"""Check that CRAFTS is installed and ready to use.

Run it from the CRAFTS folder with the skill's Python (see README.md, step 5):
  macOS:   ~/.su3-venv/bin/python check_install.py
  Windows: %USERPROFILE%\\.su3-venv\\Scripts\\python.exe check_install.py
Options: --edition macos|windows (default: this computer's system).
It downloads the database from its fixed link when the local copy is absent. Otherwise it
changes nothing, except that on Windows reading the database creates the lock file
`SU(3) Database/database/.su3-database.lock`.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import importlib
import json
import os
import shutil
import subprocess
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
HOME = Path.home()
problems = []


def line(ok, label, detail=""):
    print(f"{'OK ' if ok else 'FIX'}  {label:24s} {detail}")
    if not ok:
        problems.append(label)


def info(label, detail):
    print(f"...  {label:24s} {detail}")


def find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    extra = []
    if WINDOWS:
        extra = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin"]
    else:
        codex = HOME / ".cache/codex-runtimes/codex-primary-runtime/dependencies"
        extra = [Path("/Library/TeX/texbin"), Path("/opt/homebrew/bin"), Path("/usr/local/bin"),
                 codex / "node/bin", codex / "native/poppler/poppler/bin"]
    for folder in extra:
        for candidate in (folder / name, folder / f"{name}.exe"):
            if candidate.is_file():
                return str(candidate)
    return None


parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("--edition", choices=("macos", "windows"), default="windows" if WINDOWS else "macos")
edition = parser.parse_args().edition
skill = PACKAGE / ("crafts-windows" if edition == "windows" else "crafts")
print(f"CRAFTS folder: {PACKAGE}\nedition: {edition}\n")

# Python and its packages
line(sys.version_info >= (3, 12), "python", f"{sys.executable} {sys.version.split()[0]}"
     + ("" if sys.version_info >= (3, 12) else " (3.12 or newer needed)"))
for name in ("numpy", "lxml", "pypdfium2"):
    try:
        importlib.import_module(name)
        line(True, name)
    except ImportError:
        line(False, name, "not installed in this Python (README.md step 2)")
if WINDOWS:
    line(sys.flags.utf8_mode == 1, "PYTHONUTF8", "" if sys.flags.utf8_mode else "not set (README.md step 2W.6)")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            enabled = winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        enabled = False
    line(enabled, "long paths", "" if enabled else "off (README.md step 2W.7)")

# Programs
tools = ["node", "latexmk", "xelatex", "kpsewhich", "pdftotext", "pdftoppm", "curl"]
if WINDOWS:
    tools += ["bash", "tail", "grep"]
for tool in tools:
    path = find_tool(tool)
    line(bool(path), tool, path or "not found (README.md step 2)")
# The skill uses one Poppler folder: the folder of pdftotext must also hold pdftoppm.
pdftotext = find_tool("pdftotext")
poppler = Path(pdftotext).parent if pdftotext else None
if poppler is not None:
    together = any((poppler / name).is_file() for name in ("pdftoppm", "pdftoppm.exe"))
    line(together, "Poppler folder", str(poppler) if together else
         f"{poppler} has pdftotext but not pdftoppm; put a folder holding both first on PATH")
kpsewhich = find_tool("kpsewhich")
tex_files = ("lmroman10-regular.otf", "FandolSong-Regular.otf", "tikz-feynman.sty", "tabularray.sty", "pgfplots.sty")
found = subprocess.run([kpsewhich, *tex_files], capture_output=True, text=True).stdout.split() if kpsewhich else []
line(len(found) == len(tex_files), "TeX packages and fonts", f"{len(found)} of {len(tex_files)} found")
times = ([Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "times.ttf"] if WINDOWS else
         [Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"), Path("/Library/Fonts/Times New Roman.ttf")])
line(any(p.is_file() for p in times), "Times New Roman font")

# Skill and host links
line((skill / "SKILL.md").is_file(), "skill folder", str(skill))
for host in ("claude", "codex"):
    link = HOME / f".{host}" / "skills" / "crafts"
    if not link.exists():
        info(f"{host} link", "none (fine if you do not use this host)")
    else:
        target = link.resolve()
        line(target == skill.resolve(), f"{host} link", f"-> {target}" if target == skill.resolve()
             else f"-> {target}; it must point to {skill}")

# Every script imports
scripts = skill / "scripts"
sys.path.insert(0, str(scripts))
os.chdir(scripts)
modules = sorted(p.stem for p in scripts.glob("*.py"))
failed = []
for module in modules:
    try:
        importlib.import_module(module)
    except Exception as error:  # report every failing module, not only the first
        failed.append(f"{module} ({type(error).__name__}: {error})")
line(not failed, "skill scripts", f"all {len(modules)} modules import" if not failed else "; ".join(failed))

# The database the skill will read
try:
    from shared_database_location import resolve_experimental_database
    from experimental_database_io import load_database
    database = resolve_experimental_database()
    index = json.loads((database / "index.json").read_text(encoding="utf-8"))
    modes = load_database(database)[1]
    expected = len(index["modes"])
    line(len(modes) == expected, "database", f"{database} - {len(modes)} modes, literature through "
         f"{index['literature_scope']['through_date']}")
    if "SU3_DATABASE_ROOT" not in os.environ:
        line(database == (PACKAGE / "SU(3) Database" / "database").resolve(), "database location",
             "inside this folder")
except Exception as error:
    line(False, "database", f"{type(error).__name__}: {error}")

print("\nThe skill's runtime, as checked (give these to the AI if it asks for explicit paths):")
print(f"  python_executable = {Path(sys.executable).as_posix()}")
print(f"  node_executable   = {Path(find_tool('node')).as_posix() if find_tool('node') else 'MISSING'}")
print(f"  latexmk           = {Path(find_tool('latexmk')).as_posix() if find_tool('latexmk') else 'MISSING'}")
print(f"  poppler_bin       = {poppler.as_posix() if poppler else 'MISSING'}")
print()
print("READY" if not problems else "NOT READY - fix: " + ", ".join(problems))
sys.exit(0 if not problems else 1)
