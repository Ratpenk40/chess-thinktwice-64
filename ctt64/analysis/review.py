import io
import json
import math
import os
import sqlite3
import time

import chess.pgn
from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QBoxLayout, QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout,
)

from ctt64.library.sessions import set_games_excluded
from ctt64.training.decision import load
from ctt64.ui.appearance import COMBO_STYLE, FullScreenSwitch
from ctt64.ui.board_settings import BoardSettings, palette_button
from .correction import Branches, LinkedLines, Overview, ReviewBoard, ScrollablePage, position_score, scrolled_notes
from .engine import comparison_preview, saved_comparison
from .metrics import decision_metrics, numeric, score_text, session_time_text, summary_from_metrics, time_text
from .screen import review_options, review_preset, run_engine
from .statistics import engine_label, report_metrics


def plot_values(mode, points, best):
    """Scores already use the training player's perspective, including on replies."""
    values = []
    for ply, point in enumerate(points):
        score = point["score"]
        value = math.nan
        if numeric(score):
            if mode == "Evaluation":
                value = score / 100
            elif mode == "Delta" and ply < len(best) and numeric(best[ply]["score"]):
                value = score - best[ply]["score"]
            elif mode == "Heatmap" and ply and numeric(points[ply - 1]["score"]):
                value = score - points[ply - 1]["score"]
        values.append(value)
    return values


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
    session, player, started, mode, budget, count, delayed, paper = db.execute("""
        SELECT sessions.id, coalesce(local_collections.name, sessions.owner), started, mode, seconds, count, delayed, paper
        FROM attempts JOIN sessions ON session_id=sessions.id
        LEFT JOIN local_collections ON local_collections.player=sessions.owner
        WHERE attempts.id=?
    """, (attempt,)).fetchone()
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Session {session} · {player}")
    layout = QVBoxLayout(dialog)
    grid = table(["#", "Final", "Played", "Loss (cp)", "Change (cp)", "Time", "Over (+)",
                  "Strong first reply", "Analysis"])
    decisions = []
    elapsed = None
    skipped = pending = cancelled = missing_times = 0
    for number, (text, status, seconds, data, profile, ply, pgn) in enumerate(db.execute("""
        SELECT candidates, status, thinking_seconds, data, profile, ply, pgn FROM timed_attempts AS attempts
        JOIN games ON games.id=game_id
        LEFT JOIN reports ON attempt=attempts.id AND complete=1 WHERE session_id=? ORDER BY attempts.id
    """, (session,)), 1):
        if seconds is not None:
            elapsed = (elapsed or 0) + seconds
        duration = time_text(seconds) if seconds is not None else "—"
        if seconds is None and status == "submitted":
            missing_times += 1
        if status == "cancelled":
            cancelled += 1
            add_row(grid, [number, "—", "—", "—", "—", duration, "—", "—", "Cancelled"])
            continue
        delta = "—"
        # Exam positions can be visited in any order, so only the shared total is meaningful.
        if seconds is not None and (mode == "Per position" or (mode == "Shared" and delayed != 2)):
            delta = time_text((elapsed if mode == "Shared" else seconds) - budget, signed=True)
        final = cost = change = strong = "—"
        game = chess.pgn.read_game(io.StringIO(pgn))
        played = list(game.mainline())[ply].san()
        analysis = "Skipped"
        if status == "skipped":
            skipped += 1
        elif status == "submitted":
            final = next(item["move"] for item in json.loads(text) if item["final"])
            metrics, legal = report_metrics(data)
            if metrics is not None:
                decisions.append((legal, metrics))
                if metrics["anticipated"] is not None:
                    strong = "Yes" if metrics["anticipated"] else "No"
                if metrics["loss"] is not None:
                    cost = metrics["loss"]
                if metrics["change"] is not None:
                    change = f"{metrics['change']:+}"
                analysis = engine_label(profile)
            else:
                pending += 1
                analysis = "Pending"
        add_row(grid, [number, final, played, cost, change, duration, delta, strong, analysis])
    grid.resizeColumnsToContents()
    duration = time_text(budget) if budget else ""
    total = session_time_text(elapsed, missing_times)
    if budget and elapsed is not None and not missing_times and not cancelled:
        total += " (" + time_text(elapsed - budget * (count if mode == "Per position" else 1), True) + ")"
    feedback = ("Immediate feedback", "Delayed feedback", "Exam")[delayed]
    if paper:
        feedback += " · Paper times"
    layout.addWidget(QLabel(f"{started or 'Date unavailable'}   ·   {mode} {duration}   ·   "
                            f"{feedback}   ·   Total {total}", wordWrap=True))
    layout.addWidget(QLabel(f"{count - cancelled} completed   ·   {cancelled} cancelled   ·   "
                            f"{skipped} skipped   ·   {pending} pending   ·   "
                            f"{len(decisions)} analysed", wordWrap=True))
    grid.setAccessibleName("Session positions")
    layout.addWidget(grid, 3)
    summary = scrolled_notes(QLabel(summary_from_metrics(decisions)))
    summary.setAccessibleName("Session summary")
    layout.addWidget(summary, 2)
    available = dialog.screen().availableGeometry()
    dialog.resize(min(960, available.width() - 40), min(540, available.height() - 70))
    dialog.exec()
    dialog.deleteLater()


def review_summary(config, color):
    perspective = "White perspective" if color else "Black perspective"
    if not config:
        return f"Offline  ·  {perspective}"
    preset = review_preset(dict(config, correction=config.get("depth")))
    heading = f"{config.get('version') or 'Stockfish'}  ·  {preset}  ·  {perspective}"
    limits = []
    if "depth" in config:
        limits.append(f"Depth {config['depth']}")
    if "continuation" in config:
        limits.append(f"Continuation {config['continuation']}")
    for key in ("lines", "threads"):
        if key in config:
            unit = key[:-1] if config[key] == 1 else key
            limits.append(f"{config[key]} {unit}")
    seconds = config.get("max_seconds")
    limits.append(f"{seconds} s/search" if seconds else "No time limit")
    return "  ·  ".join([heading, *limits])


def game_flag(db, game_id):
    box = QCheckBox("Exclude game")
    box.setToolTip("Skip this game in future sessions. Keep saved answers and other games.")
    player, excluded = db.execute("SELECT player, excluded FROM games WHERE id=?", (game_id,)).fetchone()
    box.setChecked(bool(excluded))

    def change_exclusion(checked):
        try:
            set_games_excluded(db, player, [game_id], checked)
        except sqlite3.Error as error:
            box.setChecked(not checked)
            QMessageBox.warning(box, "Game exclusion", f"Could not save this change. Please retry.\n{error}")

    box.clicked.connect(change_exclusion)
    return box


def compare(parent, db, attempt):
    candidates, _, status = load(db, attempt)
    if status not in ("submitted", "skipped"):
        return
    reviewable = db.execute("""
        SELECT game_id, ply, settings, owner FROM sessions JOIN attempts ON session_id=sessions.id
        WHERE attempts.id=? AND (delayed=0 OR NOT EXISTS (
            SELECT 1 FROM attempts AS other WHERE other.session_id=sessions.id AND other.status='draft'
        ))
    """, (attempt,)).fetchone()
    if not reviewable:
        return
    game_id, ply, settings, player = reviewable
    board_settings = parent.board_settings if parent is not None else BoardSettings(db, player)
    target = game_id, ply
    ranked = json.loads(settings or "{}").get("ranked", False)
    alternate = None
    tab = 0

    def change_engine():
        nonlocal alternate, tab
        limits = review_options(dialog, db, config)
        if limits is None:
            return
        rerun = run_engine(dialog, db, [target], attempt, settings=limits)
        if not rerun:
            return
        if not rerun.completed_report:
            QMessageBox.warning(dialog, "Stockfish", rerun.message)
            return
        # A retry can produce the first completed report, which belongs in history.
        recorded = db.execute("SELECT profile FROM reports WHERE attempt=? AND complete=1", (attempt,)).fetchone()
        alternate = None if recorded == (rerun.key,) else (json.loads(rerun.key), rerun.completed_report)
        tab = dialog.views.currentIndex()
        dialog.done(Comparison.Reanalyse)

    while True:
        saved = alternate or saved_comparison(db, attempt)
        task = None
        if not saved:
            # Allow time for the first Matplotlib import within the 15-second preview target.
            task = run_engine(parent, db, [target], attempt, time.monotonic() + 12)
            saved = saved_comparison(db, attempt)
        if saved:
            config, report = saved
        else:
            # An empty profile has no cached scores. The game and answer are still reviewable.
            key = task.key if task and task.key else "{}"
            config, report = comparison_preview(db, key, target, candidates if status == "submitted" else [])
        exclude_game = game_flag(db, game_id)
        if parent is not None:
            exclude_game.toggled.connect(parent.exclude_game.setChecked)
        dialog = Comparison(parent, config, report, candidates, ranked=ranked, exclude_game=exclude_game,
                            board_settings=board_settings)
        dialog.views.setCurrentIndex(tab)
        dialog.engine_settings.clicked.connect(change_engine)
        if alternate:
            dialog.progress.setText("This review only")
        if task and not saved:
            dialog.follow(db, attempt, task)
        result = dialog.exec()
        dialog.deleteLater()
        if result not in (Comparison.Retry, Comparison.Reanalyse):
            return


class Comparison(QDialog):
    Retry = 2
    Reanalyse = 3

    def __init__(self, parent, config, report, candidates, *, ranked=False, exclude_game=None, board_settings=None):
        super().__init__(parent)
        os.environ.setdefault("MPLCONFIGDIR", QStandardPaths.writableLocation(QStandardPaths.CacheLocation))
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        self.setWindowTitle("Chess ThinkTwice 64  ·  Review")
        self.report = report
        self.candidates = candidates
        self.root = chess.Board(report["paths"]["Best play"][0]["fen"])
        self.color = self.root.turn
        self.engine_rank = None
        self.variations = []
        self.moves = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.views = QTabWidget()
        self.views.setDocumentMode(True)
        self.views.tabBar().setDrawBase(False)
        self.views.setCornerWidget(QLabel("Chess ThinkTwice 64   /   Review", objectName="brand"), Qt.TopLeftCorner)
        layout.addWidget(self.views)
        engine_bar = QHBoxLayout()
        engine_bar.setContentsMargins(16, 5, 16, 3)
        layout.addLayout(engine_bar)
        if board_settings is not None:
            engine_bar.addWidget(palette_button(board_settings, self))
        self.engine_summary = QLabel(review_summary(config, self.color), objectName="muted",
                                     wordWrap=True, textFormat=Qt.PlainText)
        engine_bar.addWidget(self.engine_summary, 1)
        self.engine_settings = QToolButton(text="Engine settings…")
        self.engine_settings.setToolTip("Choose a preset or change Stockfish limits for this review")
        engine_bar.addWidget(self.engine_settings)
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 0, 16, 6)
        layout.addLayout(footer)
        self.progress = QLabel("Analysis complete" if config else "Analysis unavailable. Check Stockfish in Settings.",
                               objectName="muted")
        self.progress.setWordWrap(True)
        self.progress.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        footer.addWidget(self.progress, 1)
        self.retry = QToolButton(text="Retry analysis")
        QShortcut("Ctrl+R", self.retry, activated=self.retry.click)
        self.retry.setToolTip("Retry analysis (Ctrl+R)")
        self.retry.clicked.connect(lambda: self.done(self.Retry))
        self.retry.setVisible(not config)
        footer.addWidget(self.retry)
        if exclude_game is not None:
            footer.addWidget(exclude_game)
        self.full_screen = FullScreenSwitch(self)
        footer.addWidget(self.full_screen)
        close = QToolButton(text="Close review")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        self.setStyleSheet(COMBO_STYLE + """
            QTabWidget::pane { border: 0; border-top: 1px solid palette(mid); }
            QTabBar, QLabel#brand { background: palette(base); }
            QLabel#brand { font-size: 15px; font-weight: 600; padding: 15px 24px 15px 20px; }
            QTabBar::tab { padding: 15px 19px; border-bottom: 3px solid transparent; }
            QTabBar::tab:hover { background: palette(button); }
            QTabBar::tab:selected { border-color: palette(highlight); color: palette(highlight); }
            QLabel#heading { font-size: 24px; font-weight: 600; color: palette(text); }
            QLabel#section { font-size: 18px; font-weight: 600; }
            QLabel#muted { color: palette(placeholder-text); }
            QLabel#eyebrow { font-size: 11px; letter-spacing: 2px; color: palette(highlight); }
            QLabel#notesTitle { border-top: 1px solid palette(mid); padding-top: 12px; color: palette(highlight); }
            QPlainTextEdit { border: none; background: palette(window); }
            QSlider::groove:horizontal { background: palette(mid); height: 4px; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: palette(highlight); }
            QSlider::handle:horizontal { background: palette(highlight); border: 2px solid palette(window);
                                         width: 12px; margin: -6px 0; border-radius: 8px; }
            QToolButton, QPushButton, QComboBox {
                background: palette(base); padding: 6px 12px; border: 1px solid palette(mid); border-radius: 6px;
            }
            QToolButton:hover, QPushButton:hover { background: palette(button); }
            QToolButton:focus, QPushButton:focus, QComboBox:focus { border-color: palette(link); }
            QTreeWidget#ranks { border: 1px solid palette(mid); border-radius: 10px; padding: 6px; }
            QTreeWidget#ranks::item { padding: 12px 2px; font-size: 15px; }
            QTreeWidget#ranks::item:selected { background: palette(highlight); color: palette(highlighted-text); }
            QHeaderView::section { padding: 9px 2px; border: none; border-bottom: 1px solid palette(mid);
                                   background: palette(base); color: palette(placeholder-text); font-size: 12px; }
        """)
        self.overview = Overview(self.root, candidates, ranked, board_settings)
        self.overview.refresh(report)
        self.views.addTab(self.overview, "Overview")
        details = ScrollablePage()
        self.views.addTab(details, "Analysis details")
        columns = QHBoxLayout(details.widget())
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setAlignment(Qt.AlignTop)
        columns.addLayout(left)
        plots = QVBoxLayout()
        columns.addLayout(plots, 1)
        self.selector = QComboBox()
        self.entries = []
        comments = {}
        initial = 0
        for choice_index, choice in enumerate(report["choices"]):
            candidate = candidates[choice["index"]]
            notes = [note for moves, note in candidate["lines"] if moves.strip()]
            for index, name in enumerate(choice["lines"]):
                kind = "Final" if choice["final"] else "Alternative"
                self.selector.addItem(f"{kind} · {candidate['move']} · {name}")
                if choice["final"] and index == 0:
                    initial = len(self.entries)
                note = notes[index] if notes else ""
                self.entries.append((choice_index, name, note))
                comments[name] = " · ".join(part for part in (candidate["reason"], note) if part)
        self.branches = Branches(self.color, comments, board_settings)
        self.branches.refresh(report)
        self.views.insertTab(1, self.branches, "Branches")
        self.linked = LinkedLines(self.color, report, comments, board_settings)
        self.views.insertTab(2, self.linked, "Compare")
        for i in range(self.views.count()):
            key = f"Ctrl+{i + 1}"
            QShortcut(key, self, activated=lambda tab=i: self.views.setCurrentIndex(tab))
            self.views.setTabToolTip(i, f"{self.views.tabText(i)} ({key})")
        self.selector.setCurrentIndex(initial)
        self.selector.setVisible(bool(self.entries))
        plots.addWidget(self.selector)
        self.detail = QLabel()
        notes = scrolled_notes(self.detail)
        notes.setFixedHeight(notes.minimumHeight())
        plots.addWidget(notes)
        self.board = ReviewBoard(self.color, board_settings)
        left.addLayout(self.board.row)
        controls = QHBoxLayout()
        left.addLayout(controls)
        self.start = QToolButton()
        self.start.setText("Start")
        self.start.clicked.connect(lambda: self.step(-self.ply))
        controls.addWidget(self.start)
        self.previous = QToolButton()
        self.previous.setArrowType(Qt.LeftArrow)
        self.previous.setToolTip("Previous move (Left)")
        self.previous.clicked.connect(lambda: self.step(-1))
        controls.addWidget(self.previous)
        self.location = QLabel(wordWrap=True)
        self.location.setAlignment(Qt.AlignCenter)
        controls.addWidget(self.location, 1)
        self.next = QToolButton()
        self.next.setArrowType(Qt.RightArrow)
        self.next.setToolTip("Next move (Right)")
        self.next.clicked.connect(lambda: self.step(1))
        controls.addWidget(self.next)
        QShortcut(Qt.Key_Left, details, activated=lambda: self.step(-1))
        QShortcut(Qt.Key_Right, details, activated=lambda: self.step(1))
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(6, 3), layout="constrained"))
        self.axes = self.canvas.figure.subplots()
        self.ply = 0
        self.selected_line = None
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.canvas.setToolTip("Click a point to follow a line. Click again to cycle through overlapping lines.")
        controls = QHBoxLayout()
        plots.addLayout(controls)
        self.plot_mode = QComboBox()
        self.plot_mode.setAccessibleName("Plot")
        self.plot_mode.addItems(["Evaluation", "Delta", "Heatmap"])
        self.plot_mode.currentTextChanged.connect(self.draw_plot)
        controls.addWidget(self.plot_mode)
        self.plot_lines = QHBoxLayout()
        controls.addLayout(self.plot_lines)
        self.toggles = {}
        dark = self.palette().window().color().lightness() < 128
        self.colors = (["#60d6e5", "#beabff", "#83d8b3", "#f8b979"] if dark else
                       ["#006985", "#7046a7", "#177047", "#a94c11"])
        roles = ["Entered", "Candidate + best"] if self.entries else []
        for role, color in zip(roles + ["Best play", "Original game"], self.colors):
            toggle = QToolButton(text=role, checkable=True, checked=True)
            toggle.setStyleSheet("QToolButton {padding: 5px; border: 1px solid palette(mid); border-radius: 4px;}"
                                 "QToolButton:checked {background: palette(base); color: " + color +
                                 "; border-bottom: 3px solid " + color + "; padding-bottom: 3px;}")
            toggle.toggled.connect(self.draw_plot)
            if len(self.toggles) % 2 == 0:
                pair = QHBoxLayout()
                self.plot_lines.addLayout(pair)
            pair.addWidget(toggle)
            self.toggles[role] = toggle
        controls.addStretch()
        self.canvas.setMinimumHeight(200)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        plots.addWidget(self.canvas, 5)
        self.readout = QLabel(wordWrap=True)
        self.readout.setAlignment(Qt.AlignCenter)
        plots.addWidget(self.readout)
        self.tabs = QTabWidget()
        plots.addWidget(self.tabs, 4)
        lines = ScrollablePage()
        self.tabs.addTab(lines, "Engine lines")
        self.line_rows = QGridLayout(lines.widget())
        self.line_rows.setContentsMargins(4, 4, 4, 4)
        self.line_rows.setSpacing(4)
        self.line_rows.setColumnStretch(10, 1)
        self.line_rows.setRowStretch(4, 1)
        lines.setStyleSheet("""
            QToolButton {padding: 3px 5px; border: 1px solid palette(midlight);
                         border-radius: 4px; background: palette(base); color: palette(text);}
            QToolButton:hover {background: palette(midlight);}
            QToolButton:checked {background: palette(highlight); color: palette(highlighted-text);}
        """)
        self.waiting = QLabel("Waiting for Stockfish to rank the starting moves…")
        self.line_rows.addWidget(self.waiting, 0, 0, 1, 11)
        self.grid = table(["Path", "Ply", "SAN", "Pawns / outcome", "Mover loss (cp)"])
        self.tabs.addTab(self.grid, "Move details")
        self.grid.currentCellChanged.connect(self.select)
        copy = QPushButton("Copy selected FEN")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.fen))
        left.addWidget(copy)
        self.cancel = QToolButton(text="Stop analysis")
        self.cancel.hide()
        footer.addWidget(self.cancel)
        self.selector.currentIndexChanged.connect(self.plot)
        self.plot(initial)
        available = self.screen().availableGeometry()
        self.resize(min(1200, available.width() - 40), min(800, available.height() - 70))
        if parent is not None:
            self.full_screen.follow(parent.full_screen)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        bar_width = self.board.bar.width() + self.board.row.spacing()
        side = max(200, min(self.width() // 2 - 48 - bar_width, self.height() - 212))
        self.overview.board.setFixedSize(side, side)
        pair = max(200, min(side, self.height() - 285))
        for board in self.linked.boards:
            board.setFixedSize(pair, pair)
        # Leave room for the plot toolbar beside the board and navigation below it.
        detail = max(200, min(self.width() * 46 // 100 - bar_width, self.height() - 240))
        self.board.setFixedSize(detail, detail)
        tools = [self.plot_mode, *self.toggles.values()]
        required = sum(tool.sizeHint().width() + self.plot_lines.spacing() for tool in tools)
        wrap = required > self.width() - detail - bar_width - 40
        self.plot_lines.setDirection(QBoxLayout.TopToBottom if wrap else QBoxLayout.LeftToRight)

    def show_lines(self):
        # The root ranking is fixed once the first search returns.
        if self.variations:
            return
        lines = self.report.get("engine_lines", [])[:4]
        if not lines and self.report["ranking"]:
            best = self.report["paths"]["Best play"][1:]
            lines = [dict(score=self.report["best"], pv=[point["uci"] for point in best])]
        if not lines:
            return
        self.waiting.hide()
        self.variations = lines
        rows = self.line_rows
        for rank, line in enumerate(lines):
            board = self.root.copy()
            rows.addWidget(QLabel("Best" if not rank else f"#{rank + 1}"), rank, 0)
            rows.addWidget(QLabel(f"<b>{score_text(line['score'])}</b>"), rank, 1)
            for ply, uci in enumerate(line["pv"][:8], 1):
                move = board.parse_uci(uci)
                number = f"{board.fullmove_number}." if board.turn else (
                    f"{board.fullmove_number}…" if ply == 1 else "")
                button = QToolButton()
                button.setText(number + board.san(move))
                if ply == 1:
                    button.setStyleSheet("font-weight: bold")
                button.setCheckable(True)
                button.clicked.connect(lambda checked, r=rank, p=ply: self.select_engine(r, p))
                rows.addWidget(button, rank, ply + 1)
                self.moves[rank, ply] = button
                board.push(move)
            tags = []
            if any(c["final"] and c["move"] == line["pv"][0] for c in self.report["choices"]):
                tags.append("Your move")
            if self.report["actual"] == line["pv"][0]:
                tags.append("Game move")
            rows.addWidget(QLabel("\n".join(tags)), rank, 10)

    def follow(self, db, attempt, task):
        self.db = db
        self.attempt = attempt
        self.task = task
        self.progress.setText("Analysing · Scores update automatically")
        self.engine_settings.setEnabled(False)
        self.retry.hide()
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
        self.engine_settings.setEnabled(True)
        self.cancel.hide()
        self.progress.setText(self.task.message)
        self.retry.setVisible(not saved_comparison(self.db, self.attempt))

    def refresh(self):
        saved = saved_comparison(self.db, self.attempt, active_profile=self.task.key)
        if not saved:
            return
        _, report = saved
        if report == self.report:
            return
        current = self.grid.currentRow()
        selected = self.points[current][0] if current >= 0 else None
        vertical = self.grid.verticalScrollBar().value()
        horizontal = self.grid.horizontalScrollBar().value()
        active = self.engine_rank, self.ply
        self.report = report
        self.overview.refresh(report)
        self.branches.refresh(report)
        self.linked.paths = report["paths"]
        self.linked.update_range()
        self.plot(self.selector.currentIndex(), selected)
        if active[0] is not None:
            self.select_engine(*active)
        # New engine lines may insert rows above the selected position.
        self.grid.verticalScrollBar().setValue(vertical + self.grid.currentRow() - current)
        self.grid.horizontalScrollBar().setValue(horizontal)

    def plot(self, index, selected=None):
        report = self.report
        names = ["Best play", "Original game"]
        self.show_lines()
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
        self.detail.setText(detail)
        if selected is None and self.grid.currentRow() >= 0:
            selected = names[self.names.index(self.selected_line)], self.ply
        self.names = names
        self.grid.setRowCount(0)
        self.points = []
        self.offsets = {}
        for name in names:
            points = report["paths"][name]
            self.offsets[name] = len(self.points)
            for ply, point in enumerate(points):
                score = score_text(point["score"])
                if point.get("terminal"):
                    score += " · " + point["terminal"]
                cost = point["loss"] if point["loss"] is not None else "—"
                add_row(self.grid, [name, ply, point["san"], score, cost])
                self.points.append(((name, ply), point))
        self.draw_plot()
        self.grid.resizeColumnsToContents()
        name, ply = selected or (names[0], 0)
        self.grid.selectRow(self.offsets[name] + min(ply, len(report["paths"][name]) - 1))

    def draw_plot(self):
        mode = self.plot_mode.currentText()
        paths = self.report["paths"]
        axes = self.axes
        axes.clear()
        background = self.palette().base().color().name()
        text = self.palette().text().color().name()
        self.canvas.figure.set_facecolor(background)
        axes.set_facecolor(background)
        axes.tick_params(colors=text, length=0, pad=6)
        axes.spines[:].set_visible(False)
        self.series = {}
        labels = []
        for name, (role, toggle), color, marker in zip(self.names, self.toggles.items(), self.colors, "osD^"):
            if not toggle.isChecked():
                continue
            values = plot_values(mode, paths[name], paths["Best play"])
            self.series[name] = values
            labels.append(role)
            if mode != "Heatmap":
                axes.plot(values, color=color, label=name, marker=marker, markersize=5, linewidth=1.8)
        width = max(len(paths[name]) for name in self.names)
        if not labels:
            axes.text(.5, .5, "Select a line above", ha="center", transform=axes.transAxes, color=text)
            axes.set_yticks([])
        elif mode == "Heatmap":
            from matplotlib.colors import LinearSegmentedColormap

            rows = [values + [math.nan] * (width - len(values)) for values in self.series.values()]
            limit = max([1] + [abs(v) for row in rows for v in row if math.isfinite(v)])
            cmap = LinearSegmentedColormap.from_list("shift", ["#ad462b", background, "#057489"])
            axes.imshow(rows, cmap=cmap, vmin=-limit, vmax=limit, aspect="auto", interpolation="nearest")
            axes.set_yticks(range(len(labels)), labels, fontsize=8)
            axes.set_title("Change since previous ply (cp)", fontsize=9, color=text)
            for row, values in enumerate(rows):
                for ply, value in enumerate(values):
                    if math.isfinite(value):
                        ink = "white" if abs(value) > limit * .55 else text
                        axes.text(ply, row, f"{value:+}", color=ink, fontsize=8, ha="center", va="center")
        else:
            axes.grid(axis="y", color=text, alpha=.12)
            axes.axhline(0, color=text, alpha=.45, linewidth=.8)
            axes.set_ylabel("Pawns" if mode == "Evaluation" else "Delta vs best play (cp)", color=text)
        axes.set_xticks(range(width))
        axes.set_xlim(-.5, width - .5)
        axes.set_xlabel("Ply  ·  Click a tick to move along the selected line", color=text, fontsize=9)
        self.cursor = axes.axvline(self.ply, color=text, linestyle=":", linewidth=1)
        self.marker = None
        self.mark_selection()

    def select(self, row, *_):
        if row < 0:
            return
        (name, ply), point = self.points[row]
        move = chess.Move.from_uci(point["uci"]) if ply else None
        self.display(name, ply, len(self.report["paths"][name]) - 1, point["fen"], move, point["score"])

    def select_engine(self, rank, ply):
        board = self.root.copy()
        moves = self.variations[rank]["pv"][:8]
        for uci in moves[:ply]:
            board.push_uci(uci)
        self.grid.setCurrentCell(-1, -1)
        fen = board.fen()
        score = position_score(self.report["paths"], ply, fen)
        self.display(f"Engine #{rank + 1}", ply, len(moves), fen, board.peek() if ply else None, score, rank)

    def step(self, delta):
        if not 0 <= self.ply + delta <= self.length:
            return
        if self.engine_rank is not None:
            self.select_engine(self.engine_rank, self.ply + delta)
        else:
            self.grid.selectRow(self.grid.currentRow() + delta)

    def display(self, name, ply, length, fen, move, score, rank=None):
        self.selected_line = name
        self.engine_rank = rank
        self.ply, self.length, self.fen = ply, length, fen
        for key, button in self.moves.items():
            button.setChecked(key == (rank, ply))
        self.start.setEnabled(ply > 0)
        self.previous.setEnabled(ply > 0)
        self.next.setEnabled(ply < length)
        end = " · End" if ply == length and length else ""
        self.location.setText(f"{name}   {ply}/{length}{end}")
        self.board.show_position(chess.Board(fen), score=score, lastmove=move)
        self.mark_selection()

    def mark_selection(self):
        from matplotlib.patches import Rectangle

        if self.marker:
            self.marker.remove()
            self.marker = None
        mode = self.plot_mode.currentText()
        ply = self.ply
        # Only the first engine variation has its own independently scored graph.
        name = "Best play" if self.engine_rank == 0 else self.selected_line
        self.cursor.set_visible(name in self.series and mode != "Heatmap")
        self.cursor.set_xdata([ply, ply])
        self.readout.clear()
        if name in self.names and ply < len(self.report["paths"][name]):
            point = self.report["paths"][name][ply]
            info = [name, point["san"], score_text(point["score"])]
            if point.get("terminal"):
                info.append(point["terminal"])
            if name not in self.series:
                info.append("Hidden on plot")
            else:
                value = self.series[name][ply]
                color = self.colors[self.names.index(name)]
                if mode != "Evaluation":
                    label = "Delta" if mode == "Delta" else "Change"
                    cp = f"{value:+} cp".replace("-", "−") if math.isfinite(value) else "—"
                    info.append(f"{label} {cp}")
                if mode == "Heatmap":
                    row = list(self.series).index(name)
                    self.marker = self.axes.add_patch(Rectangle(
                        (ply - .48, row - .48), .96, .96, fill=False, edgecolor=color, linewidth=2))
                elif math.isfinite(value):
                    self.marker, = self.axes.plot(ply, value, "o", markersize=11, color=color,
                                                  markerfacecolor="none", markeredgewidth=2)
            self.readout.setText("   ·   ".join(info))
        self.canvas.draw_idle()

    def pick(self, event):
        if event.button != 1 or not self.series:
            return
        axes = self.axes
        x, y = axes.transData.inverted().transform((event.x, event.y))
        ply = round(x)
        if not 0 <= ply < len(axes.get_xticks()):
            return
        if any(label.contains(event)[0] for label in axes.get_xticklabels()):
            self.step(min(ply, self.length) - self.ply)
            return
        if event.inaxes is not axes:
            return
        if self.plot_mode.currentText() == "Heatmap":
            row = round(y)
            if not 0 <= row < len(self.series):
                return
            name = list(self.series)[row]
            if ply >= len(self.series[name]):
                return
        else:
            # Handle one click once, even if several artists share the same point.
            hits = {}
            for name, values in self.series.items():
                if ply < len(values) and math.isfinite(values[ply]):
                    point = axes.transData.transform((ply, values[ply]))
                    distance = math.dist(point, (event.x, event.y))
                    if distance <= 9 * self.canvas.devicePixelRatioF():
                        hits[name] = distance
            if not hits:
                return
            nearest = min(hits.values())
            tied = [name for name, distance in hits.items() if distance == nearest]
            name = tied[0]
            if self.selected_line in tied:
                index = tied.index(self.selected_line)
                name = tied[(index + (ply == self.ply)) % len(tied)]
        self.grid.selectRow(self.offsets[name] + ply)
