import hashlib
import io
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPException
from typing import Literal, NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

import chess.pgn

from ctt64.analysis.metrics import loss
from .sessions import LOCAL_PGN, category, index_game
from .collections import is_local
from .pgn import corrected_pgn, game_texts, read_game
from .time_controls import TIME_CLASSES, classify


def initialize(db: sqlite3.Connection):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY, player TEXT NOT NULL, game_key TEXT NOT NULL,
            end_time INTEGER NOT NULL, time_control TEXT NOT NULL, opening TEXT NOT NULL,
            opponent TEXT NOT NULL, black INTEGER NOT NULL, plies INTEGER NOT NULL, pgn TEXT NOT NULL,
            UNIQUE(player, game_key)
        );
        CREATE TABLE IF NOT EXISTS complete_months (
            player TEXT, month TEXT, PRIMARY KEY(player, month)
        );
        CREATE TABLE IF NOT EXISTS class_filters (
            player TEXT, scope TEXT, speeds TEXT NOT NULL, PRIMARY KEY(player, scope)
        );
        CREATE TABLE IF NOT EXISTS local_collections (
            player TEXT PRIMARY KEY, name TEXT NOT NULL, folded TEXT UNIQUE NOT NULL, last_used INTEGER DEFAULT 0
        );
        INSERT OR IGNORE INTO local_collections(player,name,folded)
            SELECT 'local pgn','Local PGN','local pgn' FROM games WHERE player='local pgn' LIMIT 1;
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY, count INTEGER, mode TEXT, seconds INTEGER, delayed INTEGER,
            started TEXT, settings TEXT, current_attempt INTEGER, paper INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS positions (
            game_id INTEGER REFERENCES games, ply INTEGER, position_key TEXT, phase TEXT,
            PRIMARY KEY(game_id, ply)
        );
        CREATE TABLE IF NOT EXISTS flags (
            player TEXT, position_key TEXT, flag TEXT, PRIMARY KEY(player, position_key, flag)
        );
        CREATE TABLE IF NOT EXISTS attempts (
            id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games,
            session_id INTEGER REFERENCES sessions,
            ply INTEGER NOT NULL, candidates TEXT DEFAULT '[]',
            elapsed REAL DEFAULT 0, status TEXT DEFAULT 'draft', finished_utc TEXT, paper_seconds INTEGER,
            first_seen_utc TEXT
        );
        CREATE TABLE IF NOT EXISTS selection (id INTEGER PRIMARY KEY, player TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS branch_splits (
            player TEXT, pane TEXT, fraction REAL NOT NULL, PRIMARY KEY(player, pane)
        );
        CREATE TABLE IF NOT EXISTS player_preferences (
            player TEXT PRIMARY KEY, dark_mode INTEGER NOT NULL,
            strict INTEGER NOT NULL DEFAULT 0, branches INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS engine_options (id INTEGER PRIMARY KEY, settings TEXT);
        CREATE TABLE IF NOT EXISTS engines (binary TEXT PRIMARY KEY, version TEXT);
        CREATE TABLE IF NOT EXISTS searches (
            profile TEXT, game_id INTEGER, ply INTEGER, path TEXT, forced TEXT, lines TEXT,
            PRIMARY KEY(profile, game_id, ply, path, forced)
        );
        CREATE TABLE IF NOT EXISTS screened (
            profile TEXT, game_id INTEGER, ply INTEGER, score, category TEXT, original_loss INTEGER,
            PRIMARY KEY(profile, game_id, ply)
        );
        CREATE TABLE IF NOT EXISTS reports (
            attempt INTEGER PRIMARY KEY REFERENCES attempts, profile TEXT, data TEXT,
            complete INTEGER NOT NULL DEFAULT 1, updated_utc TEXT
        );
    """)
    if "original_loss" not in {row[1] for row in db.execute("PRAGMA table_info(screened)")}:
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE screened ADD COLUMN original_loss INTEGER")
            # Screening forced only the game move. Without a forced search, an
            # old missed opportunity must have been the second of two ranked moves.
            for row, best, text in db.execute("""
                SELECT s.rowid, s.score, (
                    SELECT lines FROM searches
                    WHERE profile=s.profile AND game_id=s.game_id AND ply=s.ply AND path=''
                    ORDER BY forced DESC LIMIT 1
                ) FROM screened s WHERE category='Missed opportunity'
            """):
                if text:
                    played = json.loads(text)[-1]["score"]
                    db.execute("UPDATE screened SET original_loss=?, category=? WHERE rowid=?",
                               (loss(best, played), category(best, None, played), row))
    if "complete" not in {row[1] for row in db.execute("PRAGMA table_info(reports)")}:
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE reports ADD COLUMN complete INTEGER NOT NULL DEFAULT 1")
            db.execute("ALTER TABLE reports ADD COLUMN updated_utc TEXT")
    if "edits" not in {row[1] for row in db.execute("PRAGMA table_info(games)")}:
        db.execute("ALTER TABLE games ADD COLUMN edits TEXT NOT NULL DEFAULT '{}'")
    if "excluded" not in {row[1] for row in db.execute("PRAGMA table_info(games)")}:
        db.execute("ALTER TABLE games ADD COLUMN excluded INTEGER NOT NULL DEFAULT 0")
    if "full_screen" not in {row[1] for row in db.execute("PRAGMA table_info(selection)")}:
        db.execute("ALTER TABLE selection ADD COLUMN full_screen INTEGER NOT NULL DEFAULT 0")
    preference_columns = {row[1] for row in db.execute("PRAGMA table_info(player_preferences)")}
    if "strict" not in preference_columns:
        db.execute("ALTER TABLE player_preferences ADD COLUMN strict INTEGER NOT NULL DEFAULT 0")
    if "branches" not in preference_columns:
        db.execute("ALTER TABLE player_preferences ADD COLUMN branches INTEGER NOT NULL DEFAULT 0")
    if "auto_sync" not in preference_columns:
        db.execute("ALTER TABLE player_preferences ADD COLUMN auto_sync INTEGER NOT NULL DEFAULT 0")
    if "last_successful_sync" not in preference_columns:
        db.execute("ALTER TABLE player_preferences ADD COLUMN last_successful_sync INTEGER")
    if "board_settings" not in preference_columns:
        # Keep existing boards tied to light/dark mode, including players with games only.
        legacy = dict(theme="Automatic", pieces="Classic", size=100)
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE player_preferences ADD COLUMN board_settings TEXT")
            db.execute("""INSERT OR IGNORE INTO player_preferences(player, dark_mode)
                          SELECT DISTINCT player, 0 FROM games""")
            db.execute("UPDATE player_preferences SET board_settings=?",
                       (json.dumps(dict(style=legacy, themes={})),))
    session_columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
    if "paper" not in session_columns:
        db.execute("ALTER TABLE sessions ADD COLUMN paper INTEGER NOT NULL DEFAULT 0")
    if "current_attempt" not in session_columns:
        db.execute("ALTER TABLE sessions ADD COLUMN current_attempt INTEGER")
    if "started" not in session_columns:
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE sessions ADD COLUMN started TEXT")
            db.execute("ALTER TABLE sessions ADD COLUMN settings TEXT")
    attempt_columns = {row[1] for row in db.execute("PRAGMA table_info(attempts)")}
    if "first_seen_utc" not in attempt_columns:
        db.execute("ALTER TABLE attempts ADD COLUMN first_seen_utc TEXT")
    if "paper_seconds" not in attempt_columns:
        db.execute("ALTER TABLE attempts ADD COLUMN paper_seconds INTEGER")
    if "finished_utc" not in attempt_columns:
        db.execute("ALTER TABLE attempts ADD COLUMN finished_utc TEXT")
    if "session_id" not in attempt_columns:
        # Upgrade the existing single-position exercises without rewriting answers.
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE attempts ADD COLUMN session_id INTEGER REFERENCES sessions")
            db.execute("""INSERT INTO sessions(id,count,mode,seconds,delayed)
                          SELECT id, 1, 'Untimed', 0, 0 FROM attempts""")
            db.execute("UPDATE attempts SET session_id=id")
            for game_id, pgn, black in db.execute("SELECT id, pgn, black FROM games"):
                index_game(db, game_id, chess.pgn.read_game(io.StringIO(pgn)), black)
    with db:
        db.execute("BEGIN")
        if "time_class" not in {row[1] for row in db.execute("PRAGMA table_info(games)")}:
            db.execute("ALTER TABLE games ADD COLUMN time_class TEXT NOT NULL DEFAULT 'rapid'")
            db.execute("ALTER TABLE games ADD COLUMN class_source TEXT NOT NULL DEFAULT 'legacy'")
            db.execute("UPDATE games SET time_class='classical', class_source='default' WHERE player=?", (LOCAL_PGN,))
            # Old complete months skipped fast and daily games. Revisit them on full sync.
            db.execute("DELETE FROM complete_months")
        if "owner" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN owner TEXT")
        if "owner" not in session_columns or "session_id" not in attempt_columns:
            db.execute("""UPDATE sessions SET owner=(
                SELECT player FROM attempts JOIN games ON games.id=game_id
                WHERE session_id=sessions.id LIMIT 1)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS protect_training_games BEFORE DELETE ON games
                  WHEN EXISTS (SELECT 1 FROM attempts WHERE game_id=OLD.id)
                  BEGIN SELECT RAISE(ABORT, 'Game has training history'); END""")
    db.execute("""
        CREATE VIEW IF NOT EXISTS timed_attempts AS
        SELECT attempts.*, CASE WHEN paper THEN paper_seconds ELSE elapsed END AS thinking_seconds
        FROM attempts JOIN sessions ON sessions.id=session_id
    """)


def player_preferences(db, player: str) -> dict[str, bool]:
    row = db.execute("SELECT dark_mode, strict, branches FROM player_preferences WHERE player=?",
                     (player,)).fetchone()
    dark, strict, branches = row or (False, False, False)
    return dict(dark_mode=bool(dark), strict=bool(strict), branches=bool(branches))


def sync_preferences(db, player: str):
    row = db.execute("SELECT auto_sync, last_successful_sync FROM player_preferences WHERE player=?",
                     (player,)).fetchone()
    return (bool(row[0]), row[1]) if row else (False, None)


def save_preferences(db, player: str, *, dark_mode=None, strict=None, branches=None, auto_sync=None):
    with db:
        db.execute("""
            INSERT INTO player_preferences(player, dark_mode, strict, branches, auto_sync)
            VALUES (:player, coalesce(:dark, 0), coalesce(:strict, 0), coalesce(:branches, 0), coalesce(:auto_sync, 0))
            ON CONFLICT(player) DO UPDATE SET dark_mode=coalesce(:dark, dark_mode),
                strict=coalesce(:strict, strict), branches=coalesce(:branches, branches),
                auto_sync=coalesce(:auto_sync, auto_sync)
        """, dict(player=player, dark=dark_mode, strict=strict, branches=branches, auto_sync=auto_sync))


def board_preferences(db, player: str) -> tuple[dict, dict[str, dict]]:
    row = db.execute("SELECT board_settings FROM player_preferences WHERE player=?", (player,)).fetchone()
    if not row or not row[0]:
        return {}, {}
    settings = json.loads(row[0])
    return settings["style"], settings["themes"]


def save_board_preferences(db, player: str, style: dict, themes: dict[str, dict]):
    with db:
        db.execute("""
            INSERT INTO player_preferences(player, dark_mode, board_settings) VALUES (?, 0, ?)
            ON CONFLICT(player) DO UPDATE SET board_settings=excluded.board_settings
        """, (player, json.dumps(dict(style=style, themes=themes))))


def fetch(url: str, key: str) -> list:
    request = Request(url, headers={"User-Agent": "Chess ThinkTwice 64/0.2 (desktop trainer)"})
    with urlopen(request, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError("Unexpected archive format")
    return data[key]


def opening_name(game, eco=""):
    code = game.headers.get("ECO", "")
    name = game.headers.get("Opening")
    if not name:
        link = game.headers.get("ECOUrl") or eco or ""
        name = unquote(urlsplit(link).path.rstrip("/").split("/")[-1]).replace("-", " ")
    return f"{code} {name}".strip() or "Unknown"


def store_game(db, game, black, values, time_class, source):
    result = db.execute("""
        INSERT INTO games(player, game_key, end_time, time_control, opening,
                          opponent, black, plies, pgn, time_class, class_source)
        VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(player, game_key) DO NOTHING
    """, (*values, time_class, source))
    if result.rowcount:
        index_game(db, result.lastrowid, game, black)
    elif source == "chess.com":
        db.execute("""UPDATE games SET time_class=?, class_source='chess.com'
                      WHERE player=? AND game_key=? AND class_source='legacy'""",
                   (time_class, values[0], values[1]))
    return bool(result.rowcount)


def local_values(game, black):
    headers = game.headers
    if black and game.end().ply() < 2:
        raise ValueError("This game has no Black moves. Choose White.")

    # A PGN date has no time zone. Use UTC consistently for local date filters.
    day = headers.get("Date", "?")
    end = 0
    if "?" not in day:
        try:
            end = int(datetime.strptime(day, "%Y.%m.%d").replace(hour=12, tzinfo=timezone.utc).timestamp())
        except ValueError:
            raise ValueError("Use YYYY.MM.DD for the PGN Date or omit it.") from None
    moves = " ".join(move.uci() for move in game.mainline_moves())
    identity = json.dumps([headers["White"], headers["Black"], day, moves])
    key = hashlib.sha256(identity.encode()).hexdigest()
    opponent = headers["White" if black else "Black"]
    return key, end, headers.get("TimeControl", "?"), opponent


def import_pgn(db, text: str, black: bool, *, changes=None, player=LOCAL_PGN, collection=None):
    if not is_local(player):
        raise ValueError("Choose a local collection.")
    text = text.strip().lstrip("\ufeff")
    game = read_game(corrected_pgn(text, changes))
    key, end, clock, opponent = local_values(game, black)
    speed, source = classify(game.headers)
    values = (player, key, end, clock, opening_name(game), opponent, black, game.end().ply(), text)
    with db:
        added = store_game(db, game, black, values, speed, source)
        if added and (collection or player == LOCAL_PGN):
            name = collection or "Local PGN"
            db.execute("""INSERT INTO local_collections(player,name,folded) VALUES (?,?,?)
                          ON CONFLICT(player) DO NOTHING""", (player, name, name.casefold()))
        if added and changes:
            db.execute("UPDATE games SET edits=?, class_source=? WHERE player=? AND game_key=?",
                       (json.dumps(changes), "manual" if changes.get("TimeClass") else source, player, key))
        return added


def export_pgn(db, game_id):
    text, edits = db.execute("SELECT pgn, edits FROM games WHERE id=?", (game_id,)).fetchone()
    return corrected_pgn(text, json.loads(edits))


def edit_game(db, game_id, changes):
    with db:
        db.execute("BEGIN IMMEDIATE")
        player, black, text, saved = db.execute(
            "SELECT player, black, pgn, edits FROM games WHERE id=?", (game_id,)).fetchone()
        if not is_local(player):
            raise ValueError("Only local PGN games can be edited.")
        edits = {**json.loads(saved), **changes}
        game = read_game(corrected_pgn(text, edits))
        key, end, clock, opponent = local_values(game, black)
        speed, source = classify(game.headers)
        if edits.get("TimeClass"):
            source = "manual"
        db.execute("""UPDATE games SET edits=?, game_key=?, end_time=?, time_control=?, opponent=?,
                      time_class=?, class_source=? WHERE id=?""",
                   (json.dumps(edits), key, end, clock, opponent, speed, source, game_id))


def import_games(db, text, player, side, name="", collection=None):
    counts = Counter()
    issues = []
    for number, (headers, raw) in enumerate(game_texts(text), 1):
        names = [headers.get(color, "?").strip() for color in ("White", "Black")]
        black = side == "Black"
        reason = ""
        try:
            if headers.variant() != chess.Board or headers.is_chess960():
                reason = "Variant"
        except ValueError:
            reason = "Variant"
        if not reason and side == "Match player":
            matches = [value.casefold() == name.strip().casefold() for value in names]
            if not name or name == "?" or sum(matches) != 1:
                reason = "Unmatched"
            black = matches[1]
        detail = ""
        if not reason:
            try:
                if not import_pgn(db, raw, black, player=player, collection=collection):
                    reason = "Duplicate"
            except (ValueError, IndexError, OverflowError, OSError) as error:
                reason, detail = "Invalid", str(error)
        counts[reason or "Imported"] += 1
        if reason:
            issues.append(f"{number}. {names[0]} vs {names[1]} — {reason} {detail}".rstrip())
    return counts, issues


def game_values(record: dict, player: str, start: int, stop: int):
    if record.get("rules") != "chess" or record.get("time_class") not in TIME_CLASSES:
        return
    names = [record[side]["username"].casefold() for side in ("white", "black")]
    if player not in names or not start <= record["end_time"] < stop:
        return

    pgn = record["pgn"]
    game = chess.pgn.read_game(io.StringIO(pgn))
    if not game or game.errors or not game.next():
        raise ValueError("Unreadable game")
    if game.headers["Result"] not in ("1-0", "0-1", "1/2-1/2"):
        return
    if game.headers.variant() != chess.Board or game.headers.is_chess960():
        return
    if game.board().fen() != chess.STARTING_FEN:
        return
    if any(not move for move in game.mainline_moves()):
        raise ValueError("Null move in game")

    key = record.get("uuid")
    if not isinstance(key, str) or not key:
        url = urlsplit(record["url"])
        key = url.path.rstrip("/")
        if not re.fullmatch(r"/game/(?:live|daily)/\d+", key):
            raise ValueError("Missing game ID")
    opening = opening_name(game, record.get("eco"))
    black = names.index(player)
    opponent = record["white" if black else "black"]["username"]
    if not isinstance(record["time_control"], str):
        raise ValueError("Missing time control")
    if not isinstance(record["end_time"], int):
        raise ValueError("Invalid game end time")
    datetime.fromtimestamp(record["end_time"])
    values = (player, key, record["end_time"], record["time_control"], opening,
              opponent, black, game.end().ply(), pgn)
    return game, black, values


class SyncResult(NamedTuple):
    status: Literal["complete", "cancelled", "failed"]
    message: str


def sync(db, player, start, stop, progress, cancelled) -> str:
    """Keep the text summary for callers that only display import totals."""
    return sync_games(db, player, start, stop, progress, cancelled).message


def sync_games(db, player, start, stop, progress, cancelled) -> SyncResult:
    player = player.strip().casefold()
    if not player or player in (".", "..") or is_local(player):
        return SyncResult("failed", "Enter a Chess.com username.")
    base = f"https://api.chess.com/pub/player/{quote(player, safe='')}/games"
    counts = Counter()
    status, message = "complete", "Sync complete."
    now = datetime.now(timezone.utc).timestamp()
    archives = None
    try:
        progress("Reading archive list…")
        archives = fetch(base + "/archives", "archives")
        for index, url in enumerate(archives, 1):
            if cancelled():
                status, message = "cancelled", "Cancelled. Completed months were saved."
                break
            # Only use the year and month from the public list.
            match = re.search(r"/games/(\d{4})/(\d{2})/?$", str(url))
            if not match:
                raise ValueError("Unexpected monthly archive URL")
            year, month = map(int, match.groups())
            first = datetime(year, month, 1, tzinfo=timezone.utc).timestamp()
            following = datetime(year + month // 12, month % 12 + 1, 1,
                                 tzinfo=timezone.utc).timestamp()
            if first >= stop or following <= start:
                continue
            label = f"{year}/{month:02}"
            if db.execute("SELECT 1 FROM complete_months WHERE player=? AND month=?",
                          (player, label)).fetchone():
                continue
            progress(f"Reading {label} ({index}/{len(archives)})…")
            records = fetch(f"{base}/{label}", "games")
            complete = start <= first and following <= min(stop, now)
            with db:
                for record in records:
                    try:
                        parsed = game_values(record, player, start, stop)
                    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, OSError):
                        counts["unreadable"] += 1
                        complete = False
                        continue
                    if not parsed:
                        counts["skipped"] += 1
                        continue
                    game, black, values = parsed
                    added = store_game(db, game, black, values, record["time_class"], "chess.com")
                    counts["new" if added else "existing"] += 1
                if complete:
                    db.execute("INSERT OR IGNORE INTO complete_months VALUES (?,?)", (player, label))
    except HTTPError as error:
        status = "failed"
        counts["failed"] += 1
        if error.code == 404 and archives is None:
            message = "Player not found. Check the username."
        elif error.code == 429:
            retry = (error.headers or {}).get("Retry-After", "")
            if retry.isdigit():
                retry += " seconds"
            message = f"Rate limited. Retry after {retry}." if retry else "Rate limited. Try later."
        else:
            message = f"Chess.com returned HTTP {error.code}. Try Sync again later."
    except (OSError, HTTPException, ValueError) as error:
        status = "failed"
        counts["failed"] += 1
        message = f"Could not read archives ({error}). Check your connection and retry Sync."
    if status == "complete" and cancelled():
        status, message = "cancelled", "Cancelled. Completed months were saved."
    if status == "complete" and not counts["unreadable"] and start <= now < stop:
        # A manual date range must not jump over a gap in automatic imports.
        with db:
            db.execute("""
                INSERT INTO player_preferences(player, dark_mode, last_successful_sync) VALUES (?, 0, ?)
                ON CONFLICT(player) DO UPDATE SET last_successful_sync=excluded.last_successful_sync
                WHERE last_successful_sync IS NULL OR last_successful_sync BETWEEN ? AND excluded.last_successful_sync
            """, (player, int(now), start))
    totals = ", ".join(f"{counts[key]} {key}" for key in
                       ("new", "existing", "skipped", "unreadable", "failed"))
    return SyncResult(status, f"{message} {totals}.")
