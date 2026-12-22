"""Read-only views of an engine report and the original submitted answer."""

import chess.svg
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QSlider,
    QScrollArea, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ctt64.ui.appearance import board_svg
from .metrics import decision_metrics, score_text


class ScrollablePage(QScrollArea):
    """Keep the tabs and engine controls in reach when a page needs scrolling."""

    def __init__(self):
        super().__init__(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        self.setWidget(QWidget())
        QApplication.instance().focusChanged.connect(self.reveal_focus)

    def reveal_focus(self, previous, current):
        if current and self.widget().isAncestorOf(current):
            self.ensureWidgetVisible(current)


def scrolled_notes(label):
    label.setTextFormat(Qt.PlainText)
    label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    area = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
    area.setWidget(label)
    area.setMinimumHeight(3 * label.fontMetrics().height() + 8)
    return area


class Overview(ScrollablePage):
    def __init__(self, root, answers, ranked):
        super().__init__()
        self.root = root
        self.ranked = ranked
        layout = QHBoxLayout(self.widget())
        layout.setSpacing(20)
        self.board = QSvgWidget()
        layout.addWidget(self.board, alignment=Qt.AlignTop)
        column = QVBoxLayout()
        layout.addLayout(column, 1)
        self.headline = QLabel(objectName="heading")
        self.headline.setWordWrap(True)
        column.addWidget(self.headline)
        self.metrics = QLabel()
        self.metrics.setWordWrap(True)
        column.addWidget(self.metrics)
        self.ranks = QTreeWidget()
        self.ranks.setRootIsDecorated(False)
        self.ranks.setHeaderLabels(["Your rank", "Move", "Engine rank", "Eval", "Source"])
        self.ranks.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        column.addWidget(self.ranks, 2)
        column.addWidget(QLabel("Your notes", objectName="section"))
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setPlaceholderText("No notes for this position.")
        notes = []
        for answer in answers:
            if answer["reason"]:
                notes.append(f"{answer['move']}   ·   {answer['reason']}")
            for moves, comment in answer["lines"]:
                if comment:
                    notes.append(f"{answer['move']} {moves}   ·   {comment}")
        self.notes.setPlainText("\n".join(notes))
        column.addWidget(self.notes, 1)

    def refresh(self, report):
        choices = report["choices"]
        order = list(dict.fromkeys(report["ranking"]))
        best = order[0] if order else None
        final = next((row["move"] for row in choices if row["final"]), None)
        roles = [(final, "Final", "#219cca"), (best, "Best", "#925be1"),
                 (report["actual"], "Game", "#dc902e")]
        arrows = []
        summary = []
        for move, role, color in roles:
            if move:
                parsed = self.root.parse_uci(move)
                arrows.append(chess.svg.Arrow(parsed.from_square, parsed.to_square, color=color))
                text = self.root.san(parsed)
            else:
                text = "Skipped" if role == "Final" else "Pending"
            summary.append(f'<span style="color:{color}">●</span> {role} {text}')
        self.headline.setText("&nbsp;&nbsp; ".join(summary))
        self.board.load(board_svg(self.root, self.root.turn, arrows=arrows))
        self.ranks.clear()
        rows = [(row["move"], row["score"]) for row in choices]
        for move, score in [(best, report["best"]), (report["actual"], report["game_score"])]:
            if move and all(other != move for other, _ in rows):
                rows.append((move, score))
        for index, (move, score) in enumerate(rows):
            rank = str(index + 1) if self.ranked and index < len(choices) else "—"
            engine_rank = str(order.index(move) + 1) if move in order else "—"
            source = " · ".join(role for uci, role, _ in roles if uci == move)
            san = self.root.san(self.root.parse_uci(move))
            self.ranks.addTopLevelItem(QTreeWidgetItem([rank, san, engine_rank, score_text(score), source]))
        if final:
            metrics = decision_metrics(report)
            labels = []
            for key, label in (("loss", "Decision loss"), ("change", "Change from game"),
                               ("generation_loss", "Generation loss"), ("ranking_loss", "Ranking loss")):
                value = metrics[key]
                text = "—" if value is None else (f"{value:+} cp" if key == "change" else f"{value} cp")
                labels.append(f"{label}  {text}")
            self.metrics.setText("     ".join(labels[:2]) + "\n" + "     ".join(labels[2:]))


class Branches(ScrollablePage):
    def __init__(self, color, notes):
        super().__init__()
        self.color = color
        self.comments = notes
        layout = QHBoxLayout(self.widget())
        left = QVBoxLayout()
        left.setAlignment(Qt.AlignTop)
        layout.addLayout(left)
        self.board = QSvgWidget()
        left.addWidget(self.board)
        self.copy = QToolButton(text="Copy selected FEN")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.fen))
        left.addWidget(self.copy)
        right = QVBoxLayout()
        layout.addLayout(right, 1)
        controls = QHBoxLayout()
        right.addLayout(controls)
        self.sources = {}
        for name in ("Your lines", "Best play", "Original game"):
            toggle = QCheckBox(name, checked=True)
            toggle.toggled.connect(self.rebuild)
            controls.addWidget(toggle)
            self.sources[name] = toggle
        self.tree = QTreeWidget()
        self.tree.setIndentation(16)
        self.tree.setHeaderLabels(["Move", "Source", "Eval"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.currentItemChanged.connect(self.select)
        right.addWidget(self.tree, 4)
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setPlaceholderText("Select a move to see your notes.")
        right.addWidget(self.notes, 1)

    def refresh(self, report):
        self.paths = report["paths"]
        self.rebuild()

    def rebuild(self):
        selected = self.tree.currentItem()
        previous = selected.data(0, Qt.UserRole) if selected else ()
        self.tree.clear()
        start = self.paths["Best play"][0]
        root = QTreeWidgetItem(self.tree, ["Start", "", score_text(start["score"])])
        root.setData(0, Qt.UserRole, ())
        nodes = {(): root}
        self.points = {(): start}
        self.sources_by_prefix = {(): []}
        for source, toggle in self.sources.items():
            if not toggle.isChecked():
                continue
            names = self.comments if source == "Your lines" else [source]
            for name in names:
                prefix = ()
                for point in self.paths[name][1:]:
                    parent = nodes[prefix]
                    prefix += (point["uci"],)
                    if prefix not in nodes:
                        nodes[prefix] = QTreeWidgetItem(parent, [point["san"], "", score_text(point["score"])])
                        nodes[prefix].setData(0, Qt.UserRole, prefix)
                        self.points[prefix] = point
                        self.sources_by_prefix[prefix] = []
                    self.sources_by_prefix[prefix].append(name)
        for prefix, item in nodes.items():
            names = self.sources_by_prefix[prefix]
            # A shared first move can belong to every reply of one candidate.
            labels = dict.fromkeys(name.partition(", line ")[0] for name in names)
            item.setText(1, " · ".join(labels) if len(names) > 1 else "".join(names))
            item.setToolTip(1, " · ".join(names))
        self.tree.expandAll()
        self.tree.setCurrentItem(nodes.get(previous, root))

    def select(self, item):
        if item is None:
            return
        prefix = item.data(0, Qt.UserRole)
        point = self.points[prefix]
        self.fen = point["fen"]
        move = chess.Move.from_uci(prefix[-1]) if prefix else None
        self.board.load(board_svg(chess.Board(self.fen), self.color, lastmove=move))
        notes = [f"{name}   ·   {self.comments[name]}" for name in self.sources_by_prefix[prefix]
                 if self.comments.get(name)]
        self.notes.setPlainText("\n".join(notes))


class LinkedLines(ScrollablePage):
    def __init__(self, color, report, notes):
        super().__init__()
        self.color = color
        self.notes = notes
        self.paths = report["paths"]
        layout = QVBoxLayout(self.widget())
        columns = QHBoxLayout()
        layout.addLayout(columns)
        self.lines, self.boards, self.labels = [], [], []
        self.fens = ["", ""]
        first = next((choice["lines"][0] for choice in report["choices"] if choice["final"]), "Original game")
        for index, name in enumerate((first, "Best play")):
            column = QVBoxLayout()
            columns.addLayout(column, 1)
            line = QComboBox()
            line.setAccessibleName("Left line" if not index else "Right line")
            line.addItems(list(self.paths))
            line.setCurrentText(name)
            line.currentIndexChanged.connect(self.update_range)
            self.lines.append(line)
            column.addWidget(line)
            board = QSvgWidget()
            self.boards.append(board)
            column.addWidget(board, alignment=Qt.AlignHCenter)
            label = QLabel()
            self.labels.append(label)
            column.addWidget(scrolled_notes(label), 1)
            copy = QToolButton(text="Copy FEN")
            copy.clicked.connect(lambda _, side=index: QApplication.clipboard().setText(self.fens[side]))
            column.addWidget(copy)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.previous = QToolButton(text="Previous")
        self.next = QToolButton(text="Next")
        self.ply = QSlider(Qt.Horizontal)
        controls.addWidget(self.previous)
        controls.addWidget(self.ply, 1)
        controls.addWidget(self.next)
        self.previous.clicked.connect(lambda: self.ply.setValue(self.ply.value() - 1))
        self.next.clicked.connect(lambda: self.ply.setValue(self.ply.value() + 1))
        QShortcut(Qt.Key_Left, self, activated=self.previous.click)
        QShortcut(Qt.Key_Right, self, activated=self.next.click)
        self.ply.valueChanged.connect(self.show_ply)
        self.ply.setValue(1)
        self.update_range()

    def update_range(self):
        self.ply.setMaximum(max(len(self.paths[line.currentText()]) - 1 for line in self.lines))
        self.show_ply()

    def show_ply(self):
        ply = self.ply.value()
        self.previous.setEnabled(ply > 0)
        self.next.setEnabled(ply < self.ply.maximum())
        for i, line in enumerate(self.lines):
            name = line.currentText()
            path = self.paths[name]
            index = min(ply, len(path) - 1)
            point = path[index]
            self.fens[i] = point["fen"]
            move = chess.Move.from_uci(point["uci"]) if index else None
            self.boards[i].load(board_svg(chess.Board(point["fen"]), self.color, lastmove=move))
            caption = f"{index}/{len(path) - 1}   ·   {point['san']}   ·   {score_text(point['score'])}"
            if index == len(path) - 1:
                caption += "   ·   End"
            self.labels[i].setText(caption + "\n" + self.notes.get(name, ""))
