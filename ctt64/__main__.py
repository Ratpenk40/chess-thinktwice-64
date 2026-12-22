import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from .library.sync import initialize
from .ui.home import Home


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setApplicationName("ctt64")
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "ctt64.db"
        db = sqlite3.connect(path)
        initialize(db)
        window = Home(db, path)
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(None, "Chess ThinkTwice 64", f"Cannot open data in {folder}: {error}")
        sys.exit(1)
    window.show()
    app.exec()
    db.close()
