"""Optional Stockfish installation for 64-bit Windows."""
import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile
from http.client import HTTPException
from pathlib import Path

from PySide6.QtCore import QThread


def install_stockfish(target: Path, cancelled):
    if target.is_file() or cancelled():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    name = target.with_suffix(".zip").name
    with urllib.request.urlopen(
        "https://api.github.com/repos/official-stockfish/Stockfish/releases/tags/sf_19", timeout=15
    ) as response:
        release = json.load(response)
    if cancelled():
        return
    asset = next((a for a in release["assets"] if a["name"] == name), None)
    if not asset or not asset.get("digest") or release["tag_name"] != "sf_19":
        raise ValueError("Official Stockfish 19 download or digest unavailable.")
    url = f"https://github.com/official-stockfish/Stockfish/releases/download/sf_19/{name}"
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        archive = Path(folder) / name
        with urllib.request.urlopen(url, timeout=20) as response, archive.open("wb") as output:
            while chunk := response.read(256 * 1024):
                if cancelled():
                    return
                digest.update(chunk)
                output.write(chunk)
        if "sha256:" + digest.hexdigest() != asset["digest"]:
            raise ValueError("Stockfish download failed the digest check.")
        executable = Path(folder) / target.name
        with zipfile.ZipFile(archive) as bundle:
            member = next((f for f in bundle.namelist() if Path(f).name == target.name), None)
            if not member:
                raise ValueError("Stockfish executable missing from archive.")
            with bundle.open(member) as source, executable.open("wb") as output:
                shutil.copyfileobj(source, output)
        if not cancelled() and not target.exists():
            executable.rename(target)


class InstallThread(QThread):
    def __init__(self, target):
        super().__init__()
        self.target = target
        self.error = ""

    def run(self):
        try:
            install_stockfish(self.target, self.isInterruptionRequested)
        except (OSError, HTTPException, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
            self.error = f"Could not install Stockfish. Retry or choose an executable. {error}"
