"""Copy the published CRAFTS experimental database from its fixed public link.

The database is kept in its own repository and no run ever changes it. The skill reads
a local copy, `SU(3) Database/database` beside the skill folder, and this module makes
that copy the first time the skill needs it.  By hand, with the skill's Python:
    python fetch_database.py            download the database if it is absent
    python fetch_database.py --update   replace the local copy with the published one
"""
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

DATABASE_LINK = "https://github.com/Charmfield/CRAFTS-database"
DATABASE_ARCHIVE = DATABASE_LINK + "/archive/refs/heads/main.zip"


def default_database():
    return Path(__file__).resolve().parents[2] / "SU(3) Database" / "database"


def _download(url, destination):
    # curl uses the system's certificates on macOS and Windows; Python is the fallback.
    curl = shutil.which("curl")
    if curl:
        done = subprocess.run([curl, "--fail", "--silent", "--show-error", "--location", "--retry", "2",
                               "--max-time", "600", "--output", str(destination), url],
                              capture_output=True, text=True)
        if done.returncode:
            raise OSError(done.stderr.strip() or f"curl exit code {done.returncode}")
    else:
        with urllib.request.urlopen(url, timeout=600) as response, open(destination, "wb") as handle:
            shutil.copyfileobj(response, handle)


def download_database(database, *, archive=DATABASE_ARCHIVE, replace=False):
    """Return `database`, downloaded from the fixed link when absent (or when `replace`)."""
    database = Path(database)
    if (database / "index.json").is_file() and not replace:
        return database
    database.parent.mkdir(parents=True, exist_ok=True)
    print(f"[database] downloading {archive}", file=sys.stderr, flush=True)
    with tempfile.TemporaryDirectory(prefix=".database-download-", dir=database.parent) as work:
        fresh = Path(work) / "database"
        try:
            _download(archive, Path(work) / "database.zip")
            with zipfile.ZipFile(Path(work) / "database.zip") as bundle:
                for member in bundle.infolist():
                    parts = member.filename.split("/")  # <repository>-main/database/<file>
                    if member.is_dir() or len(parts) < 3 or parts[1] != "database" or ".." in parts:
                        continue
                    target = fresh.joinpath(*parts[2:])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(member))
            index = json.loads((fresh / "index.json").read_text(encoding="utf-8"))
        except Exception as error:
            raise RuntimeError(
                f"The CRAFTS database could not be downloaded from {archive} ({type(error).__name__}: {error}). "
                "Allow network access for this command and run it again. Or open that link in a browser, "
                f"unpack the zip and put its `database` folder at {database}.") from error
        if (database / "index.json").is_file() and not replace:
            return database  # another process of the same run finished the copy first
        if database.exists():
            shutil.rmtree(database)
        fresh.rename(database)
    print(f"[database] ready: {len(index['modes'])} modes, literature through "
          f"{index['literature_scope']['through_date']}, at {database}", file=sys.stderr, flush=True)
    return database


if __name__ == "__main__":
    download_database(default_database(), replace="--update" in sys.argv[1:])
