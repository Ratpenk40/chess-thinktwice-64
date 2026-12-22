"""A tree of playable moves with sibling moves arranged side by side."""

from PySide6.QtCore import QModelIndex, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QTreeWidget


class BranchTree(QTreeWidget):
    def __init__(self, *, starting_position=False):
        super().__init__()
        self.cards = []
        self.extent = QSize(0, 0)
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
        self.setMinimumHeight(180)
        self.currentItemChanged.connect(self.viewport().update)

    def sizeHint(self):
        return QSize(420, 360)

    def layout_cards(self):
        self.cards = []
        leaves = 0
        height = 0
        width = 128 if self.starting_position else 166

        def place(node, y):
            nonlocal leaves, height
            left = leaves
            if node.isExpanded() and node.childCount():
                for i in range(node.childCount()):
                    place(node.child(i), y + 76)
            else:
                leaves += 1
            center = (left + leaves) * (width + 16) // 2
            node.rect = QRect(center - width // 2, y, width, 50 if node.icon(0).isNull() else 140)
            height = max(height, node.rect.bottom() + 10)
            self.cards.append(node)
            node.setToolTip(0, node.toolTip(1) or node.text(1))

        for i in range(self.topLevelItemCount()):
            place(self.topLevelItem(i), 58 if self.starting_position else 12)
        self.extent = QSize(leaves * (width + 16), height)
        self.updateGeometries()
        self.viewport().update()

    def updateGeometries(self):
        for bar, total, visible in (
            (self.horizontalScrollBar(), self.extent.width(), self.viewport().width()),
            (self.verticalScrollBar(), self.extent.height(), self.viewport().height()),
        ):
            bar.setPageStep(visible)
            bar.setRange(0, max(0, total - visible))

    def offset(self):
        center = max(0, self.viewport().width() - self.extent.width()) // 2
        return QPoint(center - self.horizontalScrollBar().value(), -self.verticalScrollBar().value())

    def visualRect(self, index):
        item = self.itemFromIndex(index)
        return getattr(item, "rect", QRect()).translated(self.offset())

    def indexAt(self, point):
        point = point - self.offset()
        for node in self.cards:
            if node.rect.contains(point):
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
        root = QRect(self.extent.width() // 2 - 68, 6, 136, 28)
        current = self.currentItem()
        path = []
        while current:
            path.append(current)
            current = current.parent()
        for node in self.cards:
            if not node.parent() and not self.starting_position:
                continue
            parent = node.parent().rect if node.parent() else root
            start = QPoint(parent.center().x(), parent.bottom())
            end = QPoint(node.rect.center().x(), node.rect.top())
            mid = (start.y() + end.y()) // 2
            curve = QPainterPath(start)
            curve.cubicTo(start.x(), mid, end.x(), mid, end.x(), end.y())
            paint.setPen(QPen(colors.link(), 2) if node in path else QPen(colors.placeholderText(), 1))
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
            paint.setPen(QPen(colors.link() if node in path else colors.button(), 2 if selected else 1))
            paint.setBrush(colors.base())
            paint.drawRoundedRect(rect, 8, 8)
            if selected:
                paint.setPen(Qt.NoPen)
                paint.setBrush(colors.link())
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
            paint.setPen((colors.link() if node in path else colors.placeholderText()).color())
            text = paint.fontMetrics().elidedText(node.text(1), Qt.ElideRight, rect.width() - 12)
            paint.drawText(rect.adjusted(2, 25, -2, -3), Qt.AlignCenter, text)
