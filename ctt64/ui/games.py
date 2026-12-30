"""Browse one player's game collection and manage exclusions for future training."""

import io
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from typing import NamedTuple

import chess.pgn
from PySide6.QtCore import QAbstractTableModel, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QInputDialog, QTableView, QVBoxLayout,
)

from ctt64.library.collections import collection_name, delete_collection, is_local, move_games, rename_collection
from ctt64.library.sessions import set_games_excluded
from ctt64.library.pgn import corrected_pgn
from ctt64.library.sync import edit_game, export_pgn
from .pgn import PgnDialog
from .time_classes import TimeClasses


class Game(NamedTuple):
    id: int
    end: int
    speed: str
    fields: list[str]


class GameRows(QAbstractTableModel):
    columns = ("Date", "Opponent", "Side", "Result", "Opening", "Time control", "Training",
               "Class", "White", "Black", "Event")

    def __init__(self, db, player):
        super().__init__()
        self.query = ""
        self.status = "All games"
        self.reload(db, player)
        self.rows = self.games.copy()
        self.speeds = {game.speed for game in self.games}

    def reload(self, db, player):
        self.games = []
        zone = timezone.utc if is_local(player) else None
        games = db.execute("""
            SELECT id, end_time, opponent, black, opening, time_control, excluded, pgn, time_class, edits
            FROM games WHERE player=? ORDER BY id DESC
        """, (player,))
        for game_id, end, opponent, black, opening, clock, excluded, pgn, speed, edits in games:
            pgn = corrected_pgn(pgn, json.loads(edits))
            day = datetime.fromtimestamp(end, zone).date().isoformat() if end else "Undated"
            headers = chess.pgn.read_headers(io.StringIO(pgn)) or {}
            result = headers.get("Result")
            if not result or result == "*":
                # Most headerless PGNs end with a result token. Avoid replaying the whole archive.
                parts = pgn.rsplit(None, 1)
                if parts and parts[-1] in ("1-0", "0-1", "1/2-1/2", "*"):
                    result = parts[-1]
                else:
                    game = chess.pgn.read_game(io.StringIO(pgn))
                    result = game.headers.get("Result") if game else None
            outcome = "Draw" if result == "1/2-1/2" else "—"
            if result in ("1-0", "0-1"):
                win = "0-1" if black else "1-0"
                outcome = "Win" if result == win else "Loss"
            fields = [day, opponent, "Black" if black else "White", outcome, opening, clock,
                      "Excluded" if excluded else "Included", speed.title()]
            for color in ("White", "Black"):
                name = headers.get(color, "?")
                elo = headers.get(color + "Elo", "")
                fields.append(f"{name} ({elo})" if elo.isdecimal() else name)
            fields.append(headers.get("Event", "?"))
            self.games.append(Game(game_id, end, speed, fields))

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(self.columns)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.columns[section]

    def data(self, index, role):
        if role in (Qt.DisplayRole, Qt.ToolTipRole) and index.isValid():
            return self.rows[index.row()].fields[index.column()]

    def sort(self, column, order):
        self.games.sort(key=lambda game: game.end if column == 0 else game.fields[column].casefold(),
                        reverse=order == Qt.DescendingOrder)
        self.filter(self.query, self.status)

    def filter(self, text, status):
        self.beginResetModel()
        self.query = text.strip().casefold()
        self.status = status
        self.rows = [g for g in self.games
                     if g.speed in self.speeds and (status == "All games" or g.fields[6] == status)
                     and (not self.query or self.query in " ".join(g.fields).casefold())]
        self.endResetModel()


class Games(QDialog):
    def __init__(self, parent, db, player):
        super().__init__(parent)
        self.db = db
        self.player = player
        self.deleted = False
        self.setWindowTitle("Games")
        available = self.screen().availableGeometry()
        self.resize(min(1080, available.width() - 40), min(680, available.height() - 65))
        self.setStyleSheet("""
            QTableView { border: 1px solid palette(mid); border-radius: 8px; background: palette(base); }
            QHeaderView::section { background: palette(button); padding: 9px 4px; border: none;
                                  border-bottom: 1px solid palette(mid); font-weight: 600; }
            QTableView::item { padding: 0 6px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        self.heading = QLabel(f"Games   ·   {collection_name(db, player)}", objectName="heading", textFormat=Qt.PlainText)
        layout.addWidget(self.heading)
        layout.addWidget(QLabel("Exclude games from future training. Your drafts and history stay intact. "
                                "Use Ctrl or Shift to select several games.", objectName="muted", wordWrap=True))
        self.speeds = TimeClasses(db)
        self.speeds.load(player)
        self.speeds.changed.connect(self.filter)
        layout.addWidget(self.speeds)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.search = QLineEdit(placeholderText="Search players, event, date or opening", accessibleName="Search games")
        self.search.setClearButtonEnabled(True)
        filters.addWidget(self.search, 1)
        self.status = QComboBox(accessibleName="Training status")
        self.status.addItems(["All games", "Included", "Excluded"])
        filters.addWidget(self.status)
        self.table = QTableView(accessibleName="Games")
        self.model = GameRows(db, player)
        self.table.setModel(self.model)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setMinimumSectionSize(76)
        for column, width in enumerate((112, 160, 84, 86, 220, 130, 113)):
            header.resizeSection(column, width)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        for column, width in enumerate((98, 165, 165, 200), 7):
            header.resizeSection(column, width)
        header.moveSection(7, 2)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.ExtendedSelection)
        self.table.sortByColumn(0, Qt.DescendingOrder)
        self.table.setSortingEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.status.currentTextChanged.connect(self.filter)
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.count = QLabel(wordWrap=True, objectName="muted")
        actions.addWidget(self.count, 1)
        self.exclude = QPushButton("Exclude games")
        self.restore = QPushButton("Restore games")
        for button in (self.exclude, self.restore):
            button.setAutoDefault(False)
            actions.addWidget(button)
        self.exclude.clicked.connect(lambda: self.set_excluded(True))
        self.restore.clicked.connect(lambda: self.set_excluded(False))
        self.edit = QPushButton("Edit game information")
        self.edit.setVisible(is_local(player))
        self.edit.clicked.connect(self.edit_game)
        filters.addWidget(self.edit)
        self.move_games = QPushButton("Move games…")
        if is_local(player):
            manage = QHBoxLayout()
            self.rename = QPushButton("Rename collection…")
            self.remove = QPushButton("Delete empty collection")
            self.rename.clicked.connect(self.rename_local)
            self.remove.clicked.connect(self.delete_local)
            self.move_games.clicked.connect(self.move_selected)
            for button in (self.move_games, self.rename, self.remove):
                manage.addWidget(button)
            layout.addLayout(manage)
        close = QPushButton("Done", objectName="primary")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        self.table.selectionModel().selectionChanged.connect(self.update_actions)
        self.model.modelReset.connect(self.update_actions)
        self.speeds.show_counts(Counter(g.speed for g in self.model.games))
        self.filter()

    def filter(self):
        self.model.speeds = self.speeds.selected
        self.model.filter(self.search.text(), self.status.currentText())

    def selected_games(self):
        return [self.model.rows[i.row()] for i in self.table.selectionModel().selectedRows()]

    def update_actions(self):
        selected = self.selected_games()
        self.edit.setEnabled(len(selected) == 1)
        self.move_games.setEnabled(bool(selected))
        self.exclude.setEnabled(any(game.fields[6] == "Included" for game in selected))
        self.restore.setEnabled(any(game.fields[6] == "Excluded" for game in selected))
        if not self.model.games:
            self.count.setText("Use Sync or Paste PGN on Home to add games.")
        elif not self.model.rows:
            self.count.setText("No matches. Try another search or filter.")
        else:
            self.count.setText(f"{len(self.model.rows)} of {len(self.model.games)} games  ·  {len(selected)} selected")

    def rename_local(self):
        name, ok = QInputDialog.getText(self, "Rename collection", "Name", text=collection_name(self.db, self.player))
        if ok:
            try:
                rename_collection(self.db, self.player, name)
                self.heading.setText(f"Games   ·   {name.strip()}")
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot rename collection", str(error))

    def delete_local(self):
        name = collection_name(self.db, self.player)
        if QMessageBox.question(self, "Delete empty collection", f"Delete {name} and its preferences?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            delete_collection(self.db, self.player)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Cannot delete collection", str(error))
            return
        self.deleted = True
        self.accept()

    def move_selected(self):
        targets = dict(self.db.execute("SELECT name,player FROM local_collections WHERE player!=? ORDER BY folded",
                                       (self.player,)))
        if not targets:
            QMessageBox.information(self, "Move games", "Create another local collection on Home first.")
            return
        name, ok = QInputDialog.getItem(self, "Move games", "Destination (history stays here)",
                                        list(targets), 0, False)
        if ok:
            try:
                move_games(self.db, self.player, targets[name], [g.id for g in self.selected_games()])
                self.reload()
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot move games", str(error))

    def edit_game(self):
        game_id = self.selected_games()[0].id
        dialog = PgnDialog(self, existing=export_pgn(self.db, game_id))
        while dialog.exec():
            try:
                edit_game(self.db, game_id, dialog.changes())
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Duplicate game", "That game already exists in this collection.")
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot edit game", str(error))
            else:
                self.reload()
                break
        dialog.deleteLater()

    def reload(self):
        self.model.reload(self.db, self.player)
        self.speeds.show_counts(Counter(g.speed for g in self.model.games))
        header = self.table.horizontalHeader()
        self.model.sort(header.sortIndicatorSection(), header.sortIndicatorOrder())

    def set_excluded(self, excluded):
        selected = self.selected_games()
        try:
            set_games_excluded(self.db, self.player, [game.id for game in selected], excluded)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Games", f"Could not save the selection. Please retry. {error}")
            return
        for game in selected:
            game.fields[6] = "Excluded" if excluded else "Included"
        header = self.table.horizontalHeader()
        self.model.sort(header.sortIndicatorSection(), header.sortIndicatorOrder())
