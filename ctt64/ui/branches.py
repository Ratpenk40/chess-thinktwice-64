"""A tree of playable moves with sibling moves arranged side by side."""

import sqlite3

from PySide6.QtCore import QModelIndex, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QSplitter, QToolButton, QTreeWidget, QWidget


class BranchBoardPane(QWidget):
    """Keep the board square when moving the divider or resizing the window."""

    def __init__(self, board, minimum, room, bar_width=0):
        super().__init__()
        self.board = board
        self.minimum = minimum
        self.room = room
        self.bar_width = bar_width
        self.setMinimumSize(minimum + bar_width, minimum + room)

    def resizeEvent(self, event):
        if self.room:
            side = max(self.minimum, min(self.width() - self.bar_width, self.height() - self.room))
            self.board.setFixedSize(side, side)


class BranchSplitter(QSplitter):
    """Keep the player's board and notes proportions independent of window size."""

    def __init__(self, orientation, first, second, settings, pane, fraction):
        super().__init__(orientation)
        self.addWidget(first)
        self.addWidget(second)
        self.setChildrenCollapsible(False)
        self.setHandleWidth(16)
        self.setStyleSheet("""
            QSplitter::handle { background: palette(mid); border-radius: 2px; }
            QSplitter::handle:horizontal { margin: 0 6px; }
            QSplitter::handle:vertical { margin: 6px 0; }
            QSplitter::handle:hover { background: palette(highlight); }
            QSplitter::handle:disabled { background: transparent; }
        """)
        self.setOpaqueResize(False)
        self.fraction = fraction
        if settings is not None:
            self.db = settings.db
            self.key = settings.player, pane
            row = self.db.execute("SELECT fraction FROM branch_splits WHERE player=? AND pane=?", self.key).fetchone()
            if row:
                self.fraction = row[0]
            self.splitterMoved.connect(self.remember)
        self.restore_split()

    def restore_split(self):
        first = round(self.fraction * 10000)
        self.setSizes([first, 10000 - first])

    def remember(self):
        sizes = self.sizes()
        self.fraction = sizes[0] / sum(sizes)
        try:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO branch_splits(player, pane, fraction) VALUES (?,?,?)",
                                (*self.key, self.fraction))
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Branch layout", f"Could not save the divider position. {error}")


class BranchTree(QTreeWidget):
    def __init__(self, *, starting_position=False):
        super().__init__()
        self.cards = []
        self.extent = QSize(0, 0)
        self.zoom = 1.0
        self.fit = None
        self.controls = QHBoxLayout()
        self.controls.setSpacing(4)
        self.controls.addStretch()
        for text, tip in (("−", "Zoom out"), ("100%", "Reset zoom"), ("+", "Zoom in"),
                          ("Fit width", "Fit all branches across"), ("Fit all", "Show the entire tree")):
            button = QToolButton(text=text, toolTip=tip, accessibleName=tip)
            self.controls.addWidget(button)
            if text == "100%":
                self.percent = button
            button.clicked.connect(lambda checked, action=text: self.change_zoom(action))
        self.starting_position = starting_position
        self.setAccessibleName("My variations")
        self.setHeaderHidden(True)
        self.setColumnCount(3)
        self.setFrameShape(QTreeWidget.NoFrame)
        self.setIndentation(0)
        self.setVerticalScrollMode(QTreeWidget.ScrollPerPixel)
        self.setHorizontalScrollMode(QTreeWidget.ScrollPerPixel)
        self.setItemsExpandable(False)
        self.setExpandsOnDoubleClick(False)
        self.setMinimumHeight(140)
        self.currentItemChanged.connect(self.viewport().update)

    def sizeHint(self):
        return QSize(420, 360)

    def layout_cards(self):
        self.cards = []
        leaves = 0
        height = 0
        width = 128 if self.starting_position else 166

        def place(node, y, branch):
            nonlocal leaves, height
            node.branch = branch
            left = leaves
            if node.isExpanded() and node.childCount():
                for i in range(node.childCount()):
                    place(node.child(i), y + 76, i if branch is None else branch)
            else:
                leaves += 1
            center = (left + leaves) * (width + 16) // 2
            node.rect = QRect(center - width // 2, y, width, 50 if node.icon(0).isNull() else 140)
            height = max(height, node.rect.bottom() + 10)
            self.cards.append(node)
            node.setToolTip(0, node.toolTip(1) or node.text(1))

        for i in range(self.topLevelItemCount()):
            place(self.topLevelItem(i), 58 if self.starting_position else 12, i if self.starting_position else None)
        self.extent = QSize(leaves * (width + 16), height)
        self.updateGeometries()
        self.viewport().update()

    def change_zoom(self, action):
        self.fit = action if action.startswith("Fit") else None
        if action == "100%":
            self.zoom = 1.0
        elif not self.fit:
            self.zoom = min(2, max(.1, self.zoom + (.1 if action == "+" else -.1)))
        self.updateGeometries()
        self.scrollTo(self.currentIndex())
        self.viewport().update()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier and event.angleDelta().y():
            self.change_zoom("+" if event.angleDelta().y() > 0 else "−")
            event.accept()
        else:
            super().wheelEvent(event)

    def updateGeometries(self):
        if self.fit and not self.extent.isEmpty():
            space = self.maximumViewportSize()
            if self.fit == "Fit all":
                self.zoom = min(1, space.width() / self.extent.width(), space.height() / self.extent.height())
            else:
                width = space.width()
                if self.extent.height() * min(1, width / self.extent.width()) > space.height():
                    width -= self.verticalScrollBar().sizeHint().width()
                self.zoom = min(1, max(1, width) / self.extent.width())
        self.percent.setText(f"{self.zoom:.0%}")
        for bar, total, visible in (
            (self.horizontalScrollBar(), self.extent.width(), self.viewport().width()),
            (self.verticalScrollBar(), self.extent.height(), self.viewport().height()),
        ):
            bar.setPageStep(visible)
            bar.setRange(0, max(0, round(total * self.zoom) - visible))

    def offset(self):
        center = max(0, self.viewport().width() - round(self.extent.width() * self.zoom)) // 2
        return QPoint(center - self.horizontalScrollBar().value(), -self.verticalScrollBar().value())

    def visualRect(self, index):
        item = self.itemFromIndex(index)
        rect = QTransform.fromScale(self.zoom, self.zoom).mapRect(getattr(item, "rect", QRect()))
        return rect.translated(self.offset())

    def indexAt(self, point):
        for node in self.cards:
            if self.visualItemRect(node).contains(point):
                return self.indexFromItem(node)
        return QModelIndex()

    def scrollTo(self, index, hint=QTreeWidget.EnsureVisible):
        rect = self.visualRect(index).adjusted(-6, -6, 6, 6)
        for bar, start, end in (
            (self.horizontalScrollBar(), rect.left(), rect.right()),
            (self.verticalScrollBar(), rect.top(), rect.bottom()),
        ):
            bar.setValue(bar.value() + min(0, start) + max(0, end - bar.pageStep()))

    def paintEvent(self, event):
        paint = QPainter(self.viewport())
        paint.setRenderHint(QPainter.Antialiasing)
        colors = self.palette()
        tile = QPixmap(16, 16)
        tile.fill(colors.window().color())
        dots = QPainter(tile)
        dots.setPen(colors.placeholderText().color())
        dots.setOpacity(.35)
        dots.drawPoint(8, 8)
        dots.end()
        paint.drawTiledPixmap(self.viewport().rect(), tile, -self.offset())
        paint.translate(self.offset())
        paint.scale(self.zoom, self.zoom)
        root = QRect(self.extent.width() // 2 - 68, 6, 136, 28)
        current = self.currentItem()
        path = []
        while current:
            path.append(current)
            current = current.parent()
        light = colors.base().color().lightness() > 128
        accents = ("#087b83", "#7551b5", "#b15e15", "#3369b6", "#b44167") if light else (
            "#54c7c5", "#b59aff", "#efa45a", "#78aff5", "#f088a7")
        for node in self.cards:
            if node.branch is None:
                node.accent = colors.link().color()
                continue
            node.accent = QColor(accents[node.branch % len(accents)])
            parent = node.parent().rect if node.parent() else root
            start = QPoint(parent.center().x(), parent.bottom())
            end = QPoint(node.rect.center().x(), node.rect.top())
            mid = (start.y() + end.y()) // 2
            curve = QPainterPath(start)
            curve.cubicTo(start.x(), mid, end.x(), mid, end.x(), end.y())
            paint.setPen(QPen(node.accent, 3 if node in path else 1.4))
            paint.drawPath(curve)
        if self.starting_position:
            paint.setBrush(colors.text())
            paint.setPen(Qt.NoPen)
            paint.drawRoundedRect(root, 14, 14)
            paint.setPen(colors.base().color())
            paint.drawText(root, Qt.AlignCenter, "Starting position")
        title = self.font()
        title.setPixelSize(15)
        title.setBold(True)
        caption = self.font()
        caption.setPixelSize(12)
        for node in self.cards:
            rect = node.rect
            selected = node == self.currentItem()
            paint.setPen(QPen(node.accent, 2.5 if selected else 1.5 if node in path else 1))
            paint.fillRect(rect.adjusted(2, 2, -2, -2), colors.base())
            tint = QColor(node.accent)
            tint.setAlpha(45 if selected else 12)
            paint.setBrush(tint)
            paint.drawRoundedRect(rect, 8, 8)
            if selected:
                paint.setPen(Qt.NoPen)
                paint.setBrush(node.accent)
                paint.drawEllipse(rect.topRight() + QPoint(-6, 5), 6, 6)
            if not node.icon(0).isNull():
                node.icon(0).paint(paint, QRect(rect.center().x() - 42, rect.top() + 49, 84, 84))
                rect = rect.adjusted(0, 0, 0, -90)
            paint.setPen(colors.text().color())
            paint.setFont(title)
            label = "    ".join(filter(None, (node.text(0), node.text(2))))
            title_box = rect.adjusted(2, 3, -2, -21) if node.text(1) else rect
            paint.drawText(title_box, Qt.AlignCenter, label)
            paint.setFont(caption)
            paint.setPen(node.accent)
            text = paint.fontMetrics().elidedText(node.text(1), Qt.ElideRight, rect.width() - 12)
            paint.drawText(rect.adjusted(2, 25, -2, -3), Qt.AlignCenter, text)
