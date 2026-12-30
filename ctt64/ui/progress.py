"""Player statistics and trends across closed training sessions."""

from bisect import bisect_right
from collections import Counter
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from ctt64.analysis.metrics import time_text
from ctt64.analysis.review import add_row, table
from ctt64.analysis.statistics import summarize
from .time_classes import TimeClasses


CP_MEASURES = ("loss", "change", "generation_loss", "ranking_loss")
MEASURES = {
    "loss": ("Decision loss", "Lower is better. 100 centipawns (cp) equal one pawn."),
    "change": ("Change from game", "Positive values mean your decision scored higher than the move you played."),
    1: ("Top 1", "How often your decision matched the engine’s first choice."),
    3: ("Top 3", "How often your decision was among the first three engine moves."),
    5: ("Top 5", "How often your decision was among the first five engine moves."),
    "considered": ("Best move considered", "Did you include the engine’s first choice among your candidates?"),
    "selected_best": ("Best candidate chosen", "Includes answers with one candidate. Tied best choices count."),
    "multi_selected_best": ("Best chosen · multiple candidates", "Only answers with at least two distinct moves."),
    "generation_loss": ("Candidate generation loss", "How far your best candidate fell short of the engine’s best move."),
    "ranking_loss": ("Ranking loss", "How much you lost by choosing another move over your best candidate."),
    "player": ("Your follow-up moves", "Your later moves within 30 cp of best. Each shared prefix counts once."),
    "opponent": ("Opponent replies", "Replies within 30 cp of the opponent’s best. Each shared prefix counts once."),
    "anticipated": ("Strong first reply anticipated", "Did you predict at least one first reply within 30 cp of best?"),
    "seconds": ("Mean thinking time", "Time per submitted answer. Unknown times are excluded."),
}


def measurement(result, key):
    value, n = result[key]
    if key == "seconds":
        return value, time_text(value) if n else "—", str(n)
    if key in CP_MEASURES:
        text = "—"
        if n:
            text = f"{value:+.1f} cp" if key == "change" else f"{value:.1f} cp"
        return value, text, str(n)
    rate = 100 * value / n if n else None
    return rate, f"{rate:.0f}%" if n else "—", f"{value}/{n}"


def breakdowns(rows, key):
    groups = {}
    for row in rows:
        value = row[key]
        if key == "seconds" and value is not None:
            value = bisect_right([60, 300, 900], value)
        groups.setdefault(value, []).append(row)

    result = {}
    for value in sorted(groups, key=lambda v: (v is None, v)):
        label = value
        if value is None:
            label = "Undated" if key == "date" else "Unknown"
        elif key == "time_class":
            label = value.title()
        elif key == "seconds":
            label = ("Under 1 min", "1 to <5 min", "5 to <15 min", "15 min or more")[value]
        elif key == "prior":
            label = "First encounter" if not value else f"{value} prior session" + ("s" if value > 1 else "")
        result[label] = groups[value]
    return result


class Trend(QWidget):
    """Daily values. Missing measurements break the line and remain in the table."""

    day_clicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(165)
        self.setAccessibleName("Daily trend")
        self.setMouseTracking(True)
        self.points = {}
        self.days = []
        self.values = []

    def show_days(self, rows, key, selected):
        self.days = []
        self.values = []
        self.selected = selected
        self.unit = "s" if key == "seconds" else "cp" if key in CP_MEASURES else "%"
        self.points.clear()
        self.labels = []
        for day, group in breakdowns(rows, "date").items():
            if day != "Undated":
                self.days.append(date.fromisoformat(day))
                value, text, sample = measurement(summarize(group), key)
                self.values.append(value)
                self.labels.append(f"{day}  ·  {text}  ·  {sample} measured")
        self.update()

    def mouseMoveEvent(self, event):
        for index, point in self.points.items():
            if (point - event.position()).manhattanLength() <= 12:
                QToolTip.showText(event.globalPosition().toPoint(), self.labels[index], self)
                return
        QToolTip.hideText()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.points:
            index = min(self.points, key=lambda i: (self.points[i] - event.position()).manhattanLength())
            if (self.points[index] - event.position()).manhattanLength() <= 12:
                self.day_clicked.emit(index)

    def paintEvent(self, event):
        self.points.clear()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        painter.setPen(palette.text().color())
        values = [v for v in self.values if v is not None]
        if not values:
            painter.drawText(self.rect(), Qt.AlignCenter, "No dated measurements for this selection")
            return
        low, high = min(0, min(values)), max(0, max(values))
        if self.unit == "%":
            high = 100
        if low == high:
            high += 1
        plot = QRectF(self.rect()).adjusted(76, 20, -44, -38)
        for step in range(3):
            y = plot.bottom() - plot.height() * step / 2
            value = low + (high - low) * step / 2
            painter.setPen(palette.button().color())
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(palette.text().color())
            painter.drawText(QRectF(0, y - 12, 69, 24), Qt.AlignRight | Qt.AlignVCenter,
                             f"{value:.3g} {self.unit}")
        span = (self.days[-1] - self.days[0]).days
        previous = None
        last_tick = -100
        for index, (day, value) in enumerate(zip(self.days, self.values)):
            part = (day - self.days[0]).days / span if span else .5
            x = plot.left() + plot.width() * part
            if day == self.days[-1] or (x - last_tick > 90 and plot.right() - x > 90):
                painter.setPen(palette.text().color())
                painter.drawText(QRectF(x - 45, plot.bottom() + 6, 90, 26), Qt.AlignCenter,
                                 day.strftime("%d %b %y"))
                last_tick = x
            if value is None:
                previous = None
                continue
            point = QPointF(x, plot.bottom() - (value - low) * plot.height() / (high - low))
            self.points[index] = point
            painter.setPen(QPen(palette.highlight().color(), 2))
            if previous is not None:
                painter.drawLine(previous, point)
            painter.setBrush(palette.highlight())
            painter.drawEllipse(point, 3, 3)
            if day.isoformat() == self.selected:
                painter.setPen(QPen(palette.link().color(), 3))
                painter.drawEllipse(point, 6, 6)
            previous = point


class Statistics(QWidget):
    def __init__(self, db):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.speeds = TimeClasses(db, "statistics")
        self.speeds.setToolTip("Counts include all attempts in closed sessions.")
        self.speeds.changed.connect(self.apply_speeds)
        layout.addWidget(self.speeds)
        filters = QHBoxLayout()
        self.metric = QComboBox(accessibleName="Measure")
        self.group = QComboBox(accessibleName="Break down by")
        for key, (label, _) in MEASURES.items():
            self.metric.addItem(label, key)
        for key, label in (("date", "Session date"), ("opening", "Opening"), ("phase", "Phase"),
                           ("time_class", "Time control"), ("seconds", "Thinking time"), ("prior", "Prior encounters"),
                           ("sampling", "Sampling"), ("engine", "Engine settings"),
                           ("calculation", "Calculation mode")):
            self.group.addItem(label, key)
        for box in (self.metric, self.group):
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(8)
            field = QVBoxLayout()
            field.addWidget(QLabel(box.accessibleName()))
            field.addWidget(box)
            filters.addLayout(field, 1)
        self.metric.currentIndexChanged.connect(self.show_measure)
        self.group.currentIndexChanged.connect(lambda: self.rebuild())
        layout.addLayout(filters)
        self.hint = QLabel(wordWrap=True)
        layout.addWidget(self.hint)
        self.headline = QLabel(objectName="section", wordWrap=True, textFormat=Qt.PlainText)
        self.counts = QLabel(wordWrap=True)
        self.trend = Trend()
        self.trend.day_clicked.connect(self.select_day)
        layout.addWidget(self.headline)
        layout.addWidget(self.counts)
        layout.addWidget(self.trend, 2)
        self.table = table(["Session date", "Value", "Measured", "Submitted", "Analysed",
                            "Pending", "Skipped", "Cancelled", "Time unknown"])
        self.table.setAccessibleName("Results by group")
        self.table.setShowGrid(False)
        self.table.setStyleSheet("QHeaderView::section { padding: 4px; border: 0; background: palette(button); }")
        self.table.currentCellChanged.connect(self.show_group)
        layout.addWidget(self.table, 2)
        self.rows = []

    def set_results(self, rows, player):
        self.all_rows = rows
        self.speeds.load(player)
        self.speeds.show_counts(Counter(row["time_class"] for row in rows))
        self.apply_speeds()

    def apply_speeds(self):
        speeds = self.speeds.selected
        self.rows = [row for row in self.all_rows if row["time_class"] in speeds]
        self.rebuild()

    def show_measure(self):
        self.rebuild(max(0, self.table.currentRow()))

    def select_day(self, index):
        if self.group.currentData() == "date":
            self.table.selectRow(index + 1)

    def rebuild(self, selected=0):
        self.table.setRowCount(0)
        if not self.rows:
            self.groups = []
            self.hint.clear()
            self.headline.setText("No attempts match the selected time controls.")
            self.counts.clear()
            self.trend.show_days([], self.metric.currentData(), None)
            return
        key = self.metric.currentData()
        hint = MEASURES[key][1]
        if key in ("player", "opponent", "anticipated"):
            hint += " The tolerance is provisional."
        self.hint.setText(hint)
        self.table.horizontalHeaderItem(0).setText(self.group.currentText())
        self.groups = [("All", self.rows), *breakdowns(self.rows, self.group.currentData()).items()]
        for label, group in self.groups:
            result = summarize(group)
            _, text, sample = measurement(result, key)
            add_row(self.table, [label, text, sample, result["submitted"],
                                 result["analysed"], result["pending"], result["skipped"],
                                 result["cancelled"], result["unknown_time"]])
            self.table.item(self.table.rowCount() - 1, 0).setToolTip(label)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(0, min(240, self.table.columnWidth(0)))
        self.table.selectRow(selected)

    def show_group(self, index, *_):
        if index < 0:
            return
        label, rows = self.groups[index]
        result = summarize(rows)
        key = self.metric.currentData()
        _, text, sample = measurement(result, key)
        measure = f"{sample} measured" if "/" not in sample else f"{sample} hits"
        self.headline.setText(f"{label}   ·   {text}   ·   {measure}")
        session_label = "session" if result["sessions"] == 1 else "sessions"
        counts = (f"{result['sessions']} {session_label}   ·   {result['submitted']} submitted   ·   "
                  f"{result['analysed']} analysed   ·   {result['pending']} pending")
        if result["unknown_time"]:
            counts += f"   ·   Missing times {result['unknown_time']}"
        if key in (3, 5):
            counts += f"   ·   {result[f'fewer_{key}']} with fewer than {key} legal moves"
        if key != "seconds" and result["pending"] and not result["analysed"]:
            counts += "\nOpen a submitted answer in History and choose Compare with Stockfish."
        self.counts.setText(counts)
        by_date = self.group.currentData() == "date"
        self.trend.show_days(self.rows if by_date else rows, key, label if by_date else None)
