import json
import random
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTabWidget,
    QVBoxLayout,
)

from ctt64.library.sessions import CATEGORIES
from .correction import ScrollablePage
from .engine import EngineTask, default_engine, options, screening, stockfish_path
from .install import InstallThread
from .metrics import numeric

DEFAULT_BOUNDS = (-300, 300)  # Centipawns


def run_engine(parent, db, targets, attempt=None, deadline=None):
    settings = options(db)
    filename = db.execute("PRAGMA database_list").fetchone()[2]
    app = QCoreApplication.instance()
    name = f"comparison:{filename}:{attempt}"
    if attempt:
        running = app.findChild(EngineTask, name)
        if running and running.isRunning():
            return running
    task = EngineTask(filename, settings, targets, attempt)
    dialog = QDialog(parent)
    dialog.setWindowTitle("Stockfish")
    layout = QVBoxLayout(dialog)
    status = QLabel("Analysing the starting position and candidates…" if attempt else "Starting Stockfish…")
    status.setMinimumWidth(360)
    layout.addWidget(status)
    cancel = QPushButton("Cancel")
    layout.addWidget(cancel)
    cancel.clicked.connect(dialog.reject)
    task.progress.connect(status.setText)
    task.finished.connect(dialog.accept)
    timer = QTimer(dialog)
    timer.setSingleShot(True)
    if deadline is not None:
        # Keep startup errors visible if the engine has yet to identify itself.
        timer.timeout.connect(lambda: dialog.accept() if task.key else None)
        task.updated.connect(dialog.accept)
        timer.start(max(0, int((deadline - time.monotonic()) * 1000)))
    task.start()
    result = dialog.exec()
    timer.stop()
    dialog.deleteLater()
    if result == QDialog.Rejected:
        task.stop()
        return
    if attempt and task.isRunning():
        # The comparison can keep running after its window closes.
        task.setObjectName(name)
        task.setParent(app)
        app.aboutToQuit.connect(task.shutdown)
        task.finished.connect(task.deleteLater)
        return task
    task.wait()
    if attempt:
        # Show the actual failure and retry action together in the review.
        return task
    QMessageBox.information(parent, "Stockfish", task.message)


def comparison_running():
    return any(task.attempt and task.isRunning()
               for task in QCoreApplication.instance().findChildren(EngineTask))


def preparation_batch(pool, scores, limit):
    # Cover distinct games first so a batch can supply a full session.
    first, rest = [], []
    for game, moves in pool.items():
        pending = [(game, ply) for ply, _ in moves if (game, ply) not in scores]
        if pending:
            first.append(random.choice(pending))
            pending.remove(first[-1])
            rest.extend(pending)
    random.shuffle(first)
    random.shuffle(rest)
    return first[:limit] + rest[:max(0, limit - len(first))]


def filter_pool(games, scores, weights, bounds):
    filtered, labels = {}, {}
    for game, moves in games.items():
        for ply, key in moves:
            result = scores.get((game, ply))
            if result is None:
                continue
            score, label = result
            if weights and not weights[label]:
                continue
            if bounds and (not numeric(score) or not bounds[0] <= score <= bounds[1]):
                continue
            filtered.setdefault(game, []).append((ply, key))
            labels[game, ply] = label
    return filtered, labels


class Screen(QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.home = home
        self.setWindowTitle("Stockfish and selection")
        outer = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        engine, selection = ScrollablePage(), ScrollablePage()
        self.tabs.addTab(engine, "Stockfish")
        self.tabs.addTab(selection, "Position selection")
        self.resize(620, min(640, home.screen().availableGeometry().height() - 70))
        layout = QVBoxLayout(engine.widget())
        form = QFormLayout()
        layout.addLayout(form)
        current = options(home.db)
        self.path = QLineEdit(current["path"])
        self.path.setPlaceholderText("Choose a Stockfish executable")
        self.path.setToolTip(self.path.text())
        self.path.textChanged.connect(self.path.setToolTip)
        browse = QPushButton("Choose executable…")
        browse.clicked.connect(self.browse)
        default = QPushButton("Use default")
        default.setEnabled(bool(default_engine()))
        default.clicked.connect(lambda: self.path.setText(default_engine()))
        source = QHBoxLayout()
        source.addWidget(self.path)
        source.addWidget(browse)
        source.addWidget(default)
        form.addRow("Stockfish", source)
        self.installer = None
        self.install = QPushButton("Install Stockfish 19 for Windows x64")
        self.install.clicked.connect(self.install_engine)
        self.install_status = QLabel("Downloads the official release. Choose OK to save your settings.")
        self.install_status.setWordWrap(True)
        form.addRow(self.install)
        form.addRow(self.install_status)
        self.fields = {}
        for key, label, maximum in [
            ("screen", "Screening depth", 128), ("correction", "Decision depth", 128),
            ("continuation", "Continuation depth", 128),
            ("threads", "Threads", 1024), ("hash", "Hash (MiB)", 1048576),
            ("lines", "Correction lines", 5),
        ]:
            field = QSpinBox()
            field.setRange(1, maximum)
            field.setValue(current[key])
            self.fields[key] = field
            form.addRow(label, field)
        self.precompute = QCheckBox("Analyse in the background while solving")
        self.precompute.setChecked(current.get("precompute", True))
        self.precompute.toggled.connect(self.update_batch)
        form.addRow(self.precompute)
        self.batch = QSpinBox()
        self.batch.setRange(1, 1000000)
        self.batch.setValue(current.get("batch", 50))
        self.batch.valueChanged.connect(self.update_batch)
        form.addRow("Positions per batch", self.batch)
        screen = QPushButton("Save engine settings and screen next batch")
        screen.clicked.connect(self.screen)
        layout.addWidget(screen)
        layout.addWidget(QLabel("Screening uses the current player, date, opening, phase and review filters."))
        self.status = QLabel(wordWrap=True)
        outer.addWidget(self.status)
        layout = QVBoxLayout(selection.widget())
        layout.addWidget(QLabel("Stratified selection and evaluation limits require screened positions."))
        self.strategy = QComboBox()
        self.strategy.addItems(["Random", "Stratified"])
        self.strategy.setCurrentIndex(int(bool(home.weights)))
        presets = QHBoxLayout()
        presets.addWidget(self.strategy)
        blunders = QPushButton("Blunders only")
        blunders.clicked.connect(lambda: self.set_weights("Blunder"))
        presets.addWidget(blunders)
        equal = QPushButton("Equal weights")
        equal.clicked.connect(lambda: self.set_weights(None))
        presets.addWidget(equal)
        layout.addLayout(presets)
        self.range = QCheckBox("Restrict evaluation in pawns from the player's side")
        self.range.setChecked(bool(home.bounds))
        layout.addWidget(self.range)
        limits = QHBoxLayout()
        self.bounds = []
        for value in home.bounds or DEFAULT_BOUNDS:
            field = QDoubleSpinBox()
            field.setRange(-1000, 1000)
            field.setValue(value / 100)
            field.setEnabled(self.range.isChecked())
            self.range.toggled.connect(field.setEnabled)
            self.bounds.append(field)
            limits.addWidget(field)
        layout.addLayout(limits)
        weights = QFormLayout()
        self.weights = {}
        labels = {"Blunder": "Blunder (original move lost ≥2 pawns)",
                  "Missed opportunity": "Missed opportunity (original move lost 1–1.99 pawns)"}
        for name in CATEGORIES:
            field = QSpinBox()
            field.setRange(0, 10000)
            field.setValue(home.weights[name] if home.weights else 1)
            self.weights[name] = field
            weights.addRow(labels.get(name, name), field)
            field.setEnabled(bool(home.weights))
            self.strategy.currentIndexChanged.connect(lambda index, box=field: box.setEnabled(bool(index)))
        layout.addLayout(weights)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.path.textChanged.connect(self.update_batch)
        for field in self.fields.values():
            field.valueChanged.connect(self.update_batch)
        self.update_batch()

    def install_engine(self):
        self.install.setEnabled(False)
        self.install_status.setText("Downloading and verifying Stockfish…")
        self.installer = InstallThread(stockfish_path())
        self.installer.finished.connect(self.installed)
        self.installer.start()

    def installed(self):
        self.install.setEnabled(True)
        if self.installer.error:
            self.install_status.setText(self.installer.error)
        else:
            self.path.setText(str(self.installer.target))
            self.install_status.setText("Stockfish is ready. Choose OK to save your settings.")

    def done(self, result):
        if self.installer and self.installer.isRunning():
            self.installer.finished.disconnect(self.installed)
            self.installer.requestInterruption()
            app = QCoreApplication.instance()
            self.installer.setParent(app)
            self.installer.finished.connect(self.installer.deleteLater)
            app.aboutToQuit.connect(self.installer.wait)
        super().done(result)

    def set_weights(self, only):
        self.strategy.setCurrentText("Stratified")
        for name, field in self.weights.items():
            field.setValue(int(only is None or name == only))

    def browse(self):
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / "engines"
        path, _ = QFileDialog.getOpenFileName(self, "Select Stockfish", str(folder), "Applications (*.exe)")
        if path:
            self.path.setText(path)

    def update_batch(self):
        self.settings = {key: field.value() for key, field in self.fields.items()}
        self.settings["path"] = self.path.text().strip() or default_engine()
        self.settings["precompute"] = self.precompute.isChecked()
        self.settings["batch"] = self.batch.value()
        scores = screening(self.home.db, self.settings, self.home.name)
        pool = [(game, ply) for game, moves in self.home.pool.items() for ply, key in moves]
        self.pending = [item for item in pool if item not in scores]
        self.status.setText(f"Screened {len(pool) - len(self.pending)} of {len(pool)} matching positions")

    def save_engine(self):
        with self.home.db:
            self.home.db.execute("INSERT OR REPLACE INTO engine_options VALUES (1,?)",
                                 (json.dumps(self.settings),))

    def screen(self):
        if comparison_running():
            self.status.setText("A comparison is running. Try screening again when it finishes.")
            return
        if not self.pending:
            self.status.setText("No matching positions left to screen.")
            return
        self.save_engine()
        targets = random.sample(self.pending, min(self.batch.value(), len(self.pending)))
        run_engine(self, self.home.db, targets)
        self.update_batch()

    def accept(self):
        if self.installer and self.installer.isRunning():
            self.install_status.setText("Wait for installation to finish or choose Cancel.")
            return
        weights = {name: field.value() for name, field in self.weights.items()}
        low, high = [round(field.value() * 100) for field in self.bounds]
        if self.range.isChecked() and low > high:
            self.tabs.setCurrentIndex(1)
            self.status.setText("The lower evaluation must not exceed the upper evaluation.")
            return
        if self.strategy.currentIndex() and not any(weights.values()):
            self.tabs.setCurrentIndex(1)
            self.status.setText("Set at least one positive weight.")
            return
        self.save_engine()
        self.home.bounds = (low, high) if self.range.isChecked() else None
        self.home.weights = weights if self.strategy.currentIndex() else None
        super().accept()
