import io
import json
import math
import os
import time

import chess.pgn
import chess.svg
from PySide6.QtCore import QStandardPaths
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .decision import load
from .engine import Analysis
from .metrics import decision_metrics, numeric, score_text, summary, time_text
from .screen import run_engine


def table(headers):
    grid = QTableWidget(0, len(headers))
    grid.setHorizontalHeaderLabels(headers)
    grid.verticalHeader().hide()
    grid.setSelectionBehavior(QAbstractItemView.SelectRows)
    grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
    return grid


def add_row(grid, values):
    row = grid.rowCount()
    grid.insertRow(row)
    for column, value in enumerate(values):
        grid.setItem(row, column, QTableWidgetItem(str(value)))


def history(parent, db, attempt):
    session, player, started, mode, budget, count, delayed = db.execute("""
        SELECT sessions.id, player, started, mode, seconds, count, delayed
        FROM attempts JOIN sessions ON session_id=sessions.id JOIN games ON games.id=game_id
        WHERE attempts.id=?
    """, (attempt,)).fetchone()
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Session {session} · {player}")
    layout = QVBoxLayout(dialog)
    grid = table(["#", "Final", "Played", "Loss (cp)", "Change (cp)", "Time", "Over (+)",
                  "Strong first reply", "Analysis"])
    reports = []
    elapsed = 0
    skipped = pending = cancelled = 0
    for number, (text, status, seconds, data, profile, ply, pgn) in enumerate(db.execute("""
        SELECT candidates, status, elapsed, data, profile, ply, pgn FROM attempts
        JOIN games ON games.id=game_id
        LEFT JOIN reports ON attempt=attempts.id AND complete=1 WHERE session_id=? ORDER BY attempts.id
    """, (session,)), 1):
        elapsed += seconds
        if status == "cancelled":
            cancelled += 1
            add_row(grid, [number, "—", "—", "—", "—", time_text(seconds), "—", "—", "Cancelled"])
            continue
        delta = "—"
        # Exam positions can be visited in any order, so only the shared total is meaningful.
        if mode == "Per position" or (mode == "Shared" and delayed != 2):
            delta = time_text((elapsed if mode == "Shared" else seconds) - budget, signed=True)
        final = cost = change = strong = "—"
        game = chess.pgn.read_game(io.StringIO(pgn))
        played = list(game.mainline())[ply].san()
        analysis = "Skipped"
        if status == "skipped":
            skipped += 1
        elif status == "submitted":
            final = next(item["move"] for item in json.loads(text) if item["final"])
            if data:
                report = json.loads(data)
                reports.append(report)
                metrics = decision_metrics(report)
                if metrics["anticipated"] is not None:
                    strong = "Yes" if metrics["anticipated"] else "No"
                if metrics["loss"] is not None:
                    cost = metrics["loss"]
                if metrics["change"] is not None:
                    change = f"{metrics['change']:+}"
                config = json.loads(profile)
                analysis = f"{config['version']} · {depth_label(config)} · {config['lines']} lines"
            else:
                pending += 1
                analysis = "Pending"
        add_row(grid, [number, final, played, cost, change, time_text(seconds), delta, strong, analysis])
    grid.resizeColumnsToContents()
    duration = time_text(budget) if budget else ""
    total = time_text(elapsed)
    if budget and not cancelled:
        total += " (" + time_text(elapsed - budget * (count if mode == "Per position" else 1), True) + ")"
    feedback = ("Immediate feedback", "Delayed feedback", "Exam")[delayed]
    layout.addWidget(QLabel(f"{started or 'Date unavailable'}   ·   {mode} {duration}   ·   "
                            f"{feedback}   ·   Total {total}"))
    layout.addWidget(QLabel(f"{count - cancelled} completed   ·   {cancelled} cancelled   ·   "
                            f"{skipped} skipped   ·   {pending} pending   ·   "
                            f"{len(reports)} analysed"))
    layout.addWidget(grid)
    layout.addWidget(QLabel(summary(reports)))
    dialog.resize(960, 540)
    dialog.exec()
    dialog.deleteLater()


def depth_label(config):
    if "continuation" in config:
        return f"decision d{config['depth']} · continuation d{config['continuation']}"
    return f"depth {config['depth']}"


REPORT = "SELECT profile, data, complete FROM reports WHERE attempt=?"


def compare(parent, db, attempt):
    # Allow time for the first Matplotlib import within the 15-second preview target.
    deadline = time.monotonic() + 12
    candidates, _, status = load(db, attempt)
    if status not in ("submitted", "skipped"):
        return
    target = db.execute("SELECT game_id, ply FROM attempts WHERE id=?", (attempt,)).fetchone()
    row = db.execute(REPORT, (attempt,)).fetchone()
    task = None
    if not row or not row[2]:
        task = run_engine(parent, db, [target], attempt, deadline)
        row = db.execute(REPORT, (attempt,)).fetchone()
    if row and row[2]:
        config, report = json.loads(row[0]), json.loads(row[1])
    elif task and task.key:
        config = json.loads(task.key)
        cached = Analysis(db, None, task.key, *target, cancelled=lambda: False)
        report = cached.correction(candidates if status == "submitted" else [])
    else:
        return
    dialog = Comparison(parent, config, report, candidates)
    if task and not (row and row[2]):
        dialog.follow(db, attempt, task)
    dialog.exec()
    dialog.deleteLater()


class Comparison(QDialog):
    def __init__(self, parent, config, report, candidates):
        super().__init__(parent)
        os.environ.setdefault("MPLCONFIGDIR", QStandardPaths.writableLocation(QStandardPaths.CacheLocation))
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        self.setWindowTitle("Compare lines")
        self.report = report
        self.candidates = candidates
        self.color = chess.Board(report["paths"]["Best play"][0]["fen"]).turn
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"{config['version']}   ·   {depth_label(config)}   ·   "
                                f"{config['lines']} lines   ·   {'White' if self.color else 'Black'} perspective"))
        self.selector = QComboBox()
        self.entries = []
        initial = 0
        for choice_index, choice in enumerate(report["choices"]):
            candidate = candidates[choice["index"]]
            notes = [note for moves, note in candidate["lines"] if moves.strip()]
            for index, name in enumerate(choice["lines"]):
                kind = "Final" if choice["final"] else "Alternative"
                self.selector.addItem(f"{kind} · {candidate['move']} · {name}")
                if choice["final"] and index == 0:
                    initial = len(self.entries)
                self.entries.append((choice_index, name, notes[index] if notes else ""))
        self.selector.setCurrentIndex(initial)
        self.selector.setVisible(bool(self.entries))
        layout.addWidget(self.selector)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.progress = QLabel("Analysis complete")
        layout.addWidget(self.progress)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.board = QSvgWidget()
        self.board.setFixedSize(320, 320)
        top.addWidget(self.board)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(6, 3), layout="constrained"))
        self.axes = self.canvas.figure.subplots()
        self.canvas.mpl_connect("pick_event", self.pick)
        top.addWidget(self.canvas)
        self.grid = table(["Path", "Ply", "SAN", "Pawns / outcome", "Mover loss (cp)"])
        layout.addWidget(self.grid)
        self.grid.currentCellChanged.connect(self.select)
        copy = QPushButton("Copy selected FEN")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.fen))
        actions = QHBoxLayout()
        actions.addWidget(copy)
        self.cancel = QPushButton("Stop analysis")
        self.cancel.hide()
        actions.addWidget(self.cancel)
        layout.addLayout(actions)
        self.selector.currentIndexChanged.connect(self.plot)
        self.plot(initial)
        self.resize(1000, 700)

    def follow(self, db, attempt, task):
        self.db = db
        self.attempt = attempt
        self.task = task
        self.progress.setText("Analysing · Scores update automatically")
        self.cancel.show()
        self.cancel.clicked.connect(task.cancel)
        task.progress.connect(self.progress.setText)
        task.updated.connect(self.refresh)
        task.finished.connect(self.finished_analysis)
        # A fast search may have finished while the graph was being constructed.
        if task.isFinished():
            self.finished_analysis()
        else:
            self.refresh()

    def finished_analysis(self):
        self.refresh()
        self.cancel.hide()
        self.progress.setText(self.task.message)

    def refresh(self):
        row = self.db.execute(REPORT, (self.attempt,)).fetchone()
        if not row or row[0] != self.task.key:
            return
        report = json.loads(row[1])
        if report == self.report:
            return
        current = self.grid.currentRow()
        selected = (self.grid.item(current, 0).text(), self.points[current][0]) if current >= 0 else None
        vertical = self.grid.verticalScrollBar().value()
        horizontal = self.grid.horizontalScrollBar().value()
        self.report = report
        self.plot(self.selector.currentIndex(), selected)
        # New engine lines may insert rows above the selected position.
        self.grid.verticalScrollBar().setValue(vertical + self.grid.currentRow() - current)
        self.grid.horizontalScrollBar().setValue(horizontal)

    def plot(self, index, selected=None):
        report = self.report
        names = ["Best play", "Original game"]
        root = chess.Board(report["paths"]["Best play"][0]["fen"])
        ranking = [root.san(root.parse_uci(move)) for move in report["ranking"]]
        detail = f"Best {score_text(report['best'])}   ·   Game {score_text(report['game_score'])}"
        if self.entries:
            choice_index, line, note = self.entries[index]
            choice = report["choices"][choice_index]
            names = [line, choice["reply"], *names]
            detail += f"   ·   Candidate {score_text(choice['score'])}"
            candidate = self.candidates[choice["index"]]
            notes = "  ·  ".join(text for text in (candidate["reason"], note) if text)
            if notes:
                detail += "\n" + notes
            if choice["final"]:
                metrics = decision_metrics(report)
                cost, change = metrics["loss"], metrics["change"]
                loss_label = f"{cost} cp" if cost is not None else "—"
                change_label = f"{change:+} cp" if change is not None else "—"
                if choice["score"] is None or report["best"] is None:
                    loss_label = "Pending"
                if choice["score"] is None or report["game_score"] is None:
                    change_label = "Pending"
                detail += f"\nDecision loss {loss_label}   ·   Change from game {change_label}"
        detail += "\nRanked moves   " + ("  ·  ".join(ranking) or "Pending")
        self.detail.setText(detail)
        self.axes.clear()
        self.axes.axhline(0, color="gray", linewidth=0.8)
        self.grid.setRowCount(0)
        self.points = []
        self.offsets = {}
        selected_row = 0
        for name in names:
            points = report["paths"][name]
            values = [p["score"] / 100 if numeric(p["score"]) else math.nan for p in points]
            artist, = self.axes.plot(range(len(values)), values, ".-", label=name, picker=5)
            self.offsets[artist] = len(self.points)
            for ply, point in enumerate(points):
                if selected == (name, ply):
                    selected_row = len(self.points)
                score = score_text(point["score"])
                if point.get("terminal"):
                    score += " · " + point["terminal"]
                cost = point["loss"] if point["loss"] is not None else "—"
                add_row(self.grid, [name, ply, point["san"], score, cost])
                self.points.append((ply, point))
        self.axes.legend(fontsize=8)
        self.axes.xaxis.get_major_locator().set_params(integer=True)
        self.axes.set(xlabel="Ply", ylabel="Pawns")
        self.cursor = self.axes.axvline(0, color="black", linestyle=":", linewidth=1)
        self.grid.resizeColumnsToContents()
        self.grid.selectRow(selected_row)

    def select(self, row, *_):
        if row < 0:
            return
        ply, point = self.points[row]
        self.fen = point["fen"]
        self.board.load(chess.svg.board(chess.Board(self.fen), orientation=self.color).encode())
        self.cursor.set_xdata([ply, ply])
        self.canvas.draw_idle()

    def pick(self, event):
        if event.artist in self.offsets and len(event.ind):
            self.grid.selectRow(self.offsets[event.artist] + int(event.ind[0]))
