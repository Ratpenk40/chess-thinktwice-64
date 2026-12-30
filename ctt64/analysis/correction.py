"""Read-only views of an engine report and the original submitted answer."""

import math

import chess.svg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QSlider,
    QScrollArea, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ctt64.ui.appearance import board_svg
from ctt64.ui.board_style import BoardStyle
from ctt64.ui.branches import BranchBoardPane, BranchSplitter, BranchTree
from .metrics import decision_metrics, numeric, score_text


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


def position_score(paths, ply, fen):
    """Engine previews may share evaluated positions with other lines, even hidden ones."""
    for path in paths.values():
        if ply < len(path) and path[ply]["fen"] == fen and path[ply].get("score") is not None:
            return path[ply]["score"]
    return None


class EvaluationBar(QWidget):
    def __init__(self, orientation):
        super().__init__()
        self.orientation = orientation
        self.setFixedWidth(44)
        self.setAccessibleName("Position evaluation")
        self.set_score(None)

    def set_score(self, score):
        text = score_text(score)
        self.setAccessibleDescription(text)
        self.setToolTip(text)
        # Scores already favor the player at the bottom, including when playing Black.
        if numeric(score):
            self.share = (1 + math.tanh(score / 500)) / 2
            self.label = text
        elif score and score.startswith(("White ", "Black ")):
            self.share = int(score.startswith("White") == self.orientation)
            self.label = "M" + score.split()[-1] if "mates in" in score else "Win"
        else:
            self.share = None
            self.label = "—"
        self.update()

    def paintEvent(self, event):
        paint = QPainter(self)
        rect = self.rect()
        if self.share is None:
            paint.fillRect(rect, self.palette().alternateBase())
            paint.setPen(self.palette().text().color())
            paint.drawText(rect, Qt.AlignCenter, self.label)
        else:
            white, black = QColor("#fafafa"), QColor("#20232b")
            bottom, top = (white, black) if self.orientation else (black, white)
            split = round(self.height() * (1 - self.share))
            paint.fillRect(rect, top)
            paint.fillRect(0, split, self.width(), self.height() - split, bottom)
            ahead = self.share >= .5
            paint.setPen(top if ahead else bottom)
            font = self.font()
            font.setBold(True)
            font.setPixelSize(12)
            paint.setFont(font)
            while paint.fontMetrics().horizontalAdvance(self.label) > self.width() - 4 and font.pixelSize() > 8:
                font.setPixelSize(font.pixelSize() - 1)
                paint.setFont(font)
            paint.drawText(rect.adjusted(0, 5, 0, -5),
                           Qt.AlignHCenter | (Qt.AlignBottom if ahead else Qt.AlignTop), self.label)
        paint.setPen(self.palette().mid().color())
        paint.drawRect(rect.adjusted(0, 0, -1, -1))


class ReviewBoard(QSvgWidget):
    """Retain each tab's position and overlays while the board appearance changes."""

    def __init__(self, orientation, settings):
        super().__init__()
        self.orientation = orientation
        self.bar = EvaluationBar(orientation)
        self.row = QHBoxLayout()
        self.row.setSpacing(6)
        self.row.setAlignment(Qt.AlignCenter)
        self.row.addWidget(self.bar)
        self.row.addWidget(self)
        self.board_style = settings.current if settings else BoardStyle()
        if settings is not None:
            settings.changed.connect(self.redraw)

    def show_position(self, board, *, score, lastmove=None, arrows=()):
        self.bar.set_score(score)
        self.position = board
        self.lastmove = lastmove
        self.arrows = arrows
        self.redraw(self.board_style)

    def redraw(self, style):
        self.board_style = style
        self.load(board_svg(self.position, self.orientation, style=style,
                            lastmove=self.lastmove, arrows=self.arrows))


class Overview(ScrollablePage):
    def __init__(self, root, answers, ranked, board_settings):
        super().__init__()
        self.root = root
        self.ranked = ranked
        layout = QHBoxLayout(self.widget())
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(32)
        left = QVBoxLayout()
        left.setSpacing(16)
        layout.addLayout(left)
        left.addWidget(QLabel("White to move" if root.turn else "Black to move", objectName="section"))
        self.board = ReviewBoard(root.turn, board_settings)
        left.addLayout(self.board.row)
        self.legend = QLabel(wordWrap=True, alignment=Qt.AlignCenter)
        left.addWidget(self.legend)
        left.addStretch()
        column = QVBoxLayout()
        column.setSpacing(12)
        layout.addLayout(column, 1)
        column.addWidget(QLabel("DECISION REVIEW", objectName="eyebrow"))
        self.headline = QLabel(objectName="heading")
        self.headline.setWordWrap(True)
        column.addWidget(self.headline)
        self.metrics = QLabel(objectName="muted")
        self.metrics.setWordWrap(True)
        column.addWidget(self.metrics)
        self.ranks = QTreeWidget(objectName="ranks")
        self.ranks.setRootIsDecorated(False)
        self.ranks.setHeaderLabels(["Your rank", "Move", "Engine rank", "Eval", "Source"])
        self.ranks.header().setStretchLastSection(False)
        self.ranks.header().setDefaultAlignment(Qt.AlignCenter)
        self.ranks.header().setSectionResizeMode(QHeaderView.Stretch)
        column.addWidget(self.ranks, 2)
        column.addWidget(QLabel("Your notes", objectName="notesTitle"))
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
        dark = self.palette().window().color().lightness() < 128
        roles = [(final, "Final", self.palette().highlight().color().name()),
                 (best, "Best", self.palette().link().color().name()),
                 (report["actual"], "Game", "#f8b979" if dark else "#a94c11")]
        arrows = []
        summary = []
        for move, role, color in roles:
            if move:
                parsed = self.root.parse_uci(move)
                ink = QColor(color).darker(135).name() if dark else color
                arrows.append(chess.svg.Arrow(parsed.from_square, parsed.to_square, color=ink))
                text = self.root.san(parsed)
            else:
                text = "Skipped" if role == "Final" else "Pending"
            summary.append(f'<span style="color:{color}">●</span> {role} {text}')
        self.legend.setText("&nbsp;&nbsp; ".join(summary))
        moves = [choice["move"] for choice in choices]
        headline = "Your decision"
        if not final:
            headline = "You skipped this position."
        elif best == final:
            headline = "You chose the best move."
        elif self.ranked and best in moves[:5]:
            ordinal = ("first", "second", "third", "fourth", "fifth")[moves.index(best)]
            headline = f"You ranked the best move {ordinal}."
        elif best:
            headline = f"Stockfish preferred {self.root.san(self.root.parse_uci(best))}."
        self.headline.setText(headline)
        self.board.show_position(self.root, score=report["best"], arrows=arrows)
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
            item = QTreeWidgetItem([rank, san, engine_rank, score_text(score), source])
            item.setToolTip(4, source)
            ink = next((color for uci, _, color in roles if move == uci), None)
            for column in range(5):
                item.setTextAlignment(column, Qt.AlignCenter)
                if move == best:
                    item.setBackground(column, self.palette().button())
                if ink:
                    item.setForeground(column, QColor(ink))
            self.ranks.addTopLevelItem(item)
        if final:
            metrics = decision_metrics(report)
            cells = []
            secondary = []
            ink = self.palette().text().color().name()
            for key, label in (("loss", "Decision loss"), ("change", "Change from game"),
                               ("generation_loss", "Generation loss"), ("ranking_loss", "Ranking loss")):
                value = metrics[key]
                text = "—" if value is None else (f"{value:+} cp" if key == "change" else f"{value} cp")
                if key in ("loss", "change"):
                    cells.append(f'<td width="50%">{label}<br><span style="color:{ink};font-size:20px">{text}</span></td>')
                else:
                    secondary.append(f"{label}  {text}")
            self.metrics.setText('<table width="100%"><tr>' + "".join(cells) + "</tr></table>"
                                 + " &nbsp; · &nbsp; ".join(secondary))


class Branches(ScrollablePage):
    def __init__(self, color, notes, board_settings):
        super().__init__()
        self.comments = notes
        layout = QHBoxLayout(self.widget())
        layout.setContentsMargins(24, 20, 24, 16)
        self.board = ReviewBoard(color, board_settings)
        board_pane = BranchBoardPane(self.board, 200, 90, self.board.bar.width() + self.board.row.spacing())
        left = QVBoxLayout(board_pane)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(14)
        left.setAlignment(Qt.AlignTop)
        self.position = QLabel(objectName="section")
        left.addWidget(self.position)
        left.addLayout(self.board.row)
        self.copy = QToolButton(text="Copy selected FEN")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.fen))
        left.addWidget(self.copy)
        tree_pane = QWidget()
        right = QVBoxLayout(tree_pane)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        controls = QHBoxLayout()
        right.addLayout(controls)
        alternatives = QHBoxLayout()
        right.addLayout(alternatives)
        self.sources = {}
        for row, names in ((controls, ("Your lines", "Best play", "Original game")),
                           (alternatives, ("Engine #2", "Engine #3", "Engine #4"))):
            for name in names:
                toggle = QCheckBox(name, checked=row is controls)
                toggle.toggled.connect(self.rebuild)
                row.addWidget(toggle)
                self.sources[name] = toggle
        self.tree = BranchTree()
        self.tree.setAccessibleName("Variation tree")
        self.tree.currentItemChanged.connect(self.select)
        right.addLayout(self.tree.controls)
        notes_pane = QWidget()
        notes = QVBoxLayout(notes_pane)
        notes.setContentsMargins(0, 4, 0, 0)
        notes.addWidget(QLabel("Your notes", objectName="notesTitle"))
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setPlaceholderText("Select a move to see your notes.")
        notes.addWidget(self.notes)
        right.addWidget(BranchSplitter(Qt.Vertical, self.tree, notes_pane, board_settings, "review notes", .78), 1)
        layout.addWidget(BranchSplitter(Qt.Horizontal, board_pane, tree_pane, board_settings, "review board", .4))

    def refresh(self, report):
        self.paths = report["paths"].copy()
        self.candidate_labels = {
            key: f"Candidate {choice['index'] + 1}"
            for choice in report["choices"] for key in choice["lines"]
        }
        start = self.paths["Best play"][0]
        lines = report.get("engine_lines", [])
        for rank in range(2, 5):
            name = f"Engine #{rank}"
            toggle = self.sources[name]
            available = rank <= len(lines) and bool(lines[rank - 1]["pv"])
            toggle.setVisible(available)
            if not available:
                continue
            line = lines[rank - 1]
            board = chess.Board(start["fen"])
            path = [start]
            for uci in line["pv"][:8]:
                move = board.parse_uci(uci)
                san = board.san(move)
                board.push(move)
                path.append(dict(uci=uci, san=san, fen=board.fen()))
            # The line estimate belongs to the root, never to a later position.
            toggle.setText(f"#{rank}  {path[1]['san']}  {score_text(line['score'])}")
            toggle.setToolTip(f"Stockfish line #{rank}")
            self.paths[name] = path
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
            if toggle.isHidden() or not toggle.isChecked():
                continue
            names = self.comments if source == "Your lines" else [source]
            for name in names:
                prefix = ()
                for point in self.paths[name][1:]:
                    parent = nodes[prefix]
                    prefix += (point["uci"],)
                    if prefix not in nodes:
                        if point.get("score") is None:
                            value = position_score(self.paths, len(prefix), point["fen"])
                            if value is not None:
                                point = dict(point, score=value)
                        score = score_text(point["score"]) if "score" in point else ""
                        nodes[prefix] = QTreeWidgetItem(parent, [point["san"], "", score])
                        nodes[prefix].setData(0, Qt.UserRole, prefix)
                        self.points[prefix] = point
                        self.sources_by_prefix[prefix] = []
                    self.sources_by_prefix[prefix].append(name)
        for prefix, item in nodes.items():
            names = self.sources_by_prefix[prefix]
            # A shared first move can belong to every reply of one candidate.
            labels = dict.fromkeys(self.candidate_labels.get(name, name) for name in names)
            item.setText(1, " · ".join(labels) if len(names) > 1 else "".join(names))
            item.setToolTip(1, " · ".join(names))
        self.tree.expandAll()
        self.tree.layout_cards()
        self.tree.setCurrentItem(nodes.get(previous, root))

    def select(self, item):
        if item is None:
            return
        prefix = item.data(0, Qt.UserRole)
        point = self.points[prefix]
        self.fen = point["fen"]
        self.position.setText(f"After {point['san']}" if prefix else "Starting position")
        move = chess.Move.from_uci(prefix[-1]) if prefix else None
        self.board.show_position(chess.Board(self.fen), score=point.get("score"), lastmove=move)
        notes = [f"{name}   ·   {self.comments[name]}" for name in self.sources_by_prefix[prefix]
                 if self.comments.get(name)]
        self.notes.setPlainText("\n".join(notes))


class LinkedLines(ScrollablePage):
    def __init__(self, color, report, notes, board_settings):
        super().__init__()
        self.notes = notes
        self.paths = report["paths"]
        layout = QVBoxLayout(self.widget())
        layout.setContentsMargins(22, 14, 22, 10)
        columns = QHBoxLayout()
        columns.setSpacing(28)
        layout.addLayout(columns)
        self.lines, self.boards, self.labels = [], [], []
        self.fens = ["", ""]
        first = next((choice["lines"][0] for choice in report["choices"] if choice["final"]), "Original game")
        for index, name in enumerate((first, "Best play")):
            column = QVBoxLayout()
            column.setSpacing(8)
            columns.addLayout(column, 1)
            line = QComboBox()
            line.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            line.setMinimumContentsLength(9)
            line.setAccessibleName("Left line" if not index else "Right line")
            for key in self.paths:
                line.addItem(key, key)
            line.setCurrentIndex(line.findData(name))
            line.currentIndexChanged.connect(self.update_range)
            self.lines.append(line)
            heading = QHBoxLayout()
            column.addLayout(heading)
            heading.addWidget(line, 1)
            copy = QToolButton(text="Copy FEN")
            copy.clicked.connect(lambda _, side=index: QApplication.clipboard().setText(self.fens[side]))
            heading.addWidget(copy)
            board = ReviewBoard(color, board_settings)
            self.boards.append(board)
            column.addLayout(board.row)
            label = QLabel()
            self.labels.append(label)
            column.addWidget(scrolled_notes(label), 1)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.previous = QToolButton(text="Previous")
        self.next = QToolButton(text="Next")
        self.ply = QSlider(Qt.Horizontal)
        controls.addStretch(1)
        controls.addWidget(QLabel("Linked moves", objectName="muted"))
        controls.addWidget(self.previous)
        controls.addWidget(self.ply, 1)
        controls.addWidget(self.next)
        controls.addStretch(1)
        self.previous.clicked.connect(lambda: self.ply.setValue(self.ply.value() - 1))
        self.next.clicked.connect(lambda: self.ply.setValue(self.ply.value() + 1))
        QShortcut(Qt.Key_Left, self, activated=self.previous.click)
        QShortcut(Qt.Key_Right, self, activated=self.next.click)
        self.ply.valueChanged.connect(self.show_ply)
        self.ply.setValue(1)
        self.update_range()

    def update_range(self):
        self.ply.setMaximum(max(len(self.paths[line.currentData()]) - 1 for line in self.lines))
        self.show_ply()

    def show_ply(self):
        ply = self.ply.value()
        self.previous.setEnabled(ply > 0)
        self.next.setEnabled(ply < self.ply.maximum())
        for i, line in enumerate(self.lines):
            name = line.currentData()
            path = self.paths[name]
            index = min(ply, len(path) - 1)
            point = path[index]
            self.fens[i] = point["fen"]
            move = chess.Move.from_uci(point["uci"]) if index else None
            self.boards[i].show_position(chess.Board(point["fen"]), score=point["score"], lastmove=move)
            caption = f"{index}/{len(path) - 1}   ·   {point['san']}   ·   {score_text(point['score'])}"
            if index == len(path) - 1:
                caption += "   ·   End"
            self.labels[i].setText(caption + "\n" + self.notes.get(name, ""))
