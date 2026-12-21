import io
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

import chess.pgn

from .sessions import index_game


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
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY, count INTEGER, mode TEXT, seconds INTEGER, delayed INTEGER,
            started TEXT, settings TEXT, current_attempt INTEGER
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
            elapsed REAL DEFAULT 0, status TEXT DEFAULT 'draft'
        );
        CREATE TABLE IF NOT EXISTS selection (id INTEGER PRIMARY KEY, player TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS engine_options (id INTEGER PRIMARY KEY, settings TEXT);
        CREATE TABLE IF NOT EXISTS engines (binary TEXT PRIMARY KEY, version TEXT);
        CREATE TABLE IF NOT EXISTS searches (
            profile TEXT, game_id INTEGER, ply INTEGER, path TEXT, forced TEXT, lines TEXT,
            PRIMARY KEY(profile, game_id, ply, path, forced)
        );
        CREATE TABLE IF NOT EXISTS screened (
            profile TEXT, game_id INTEGER, ply INTEGER, score, category TEXT,
            PRIMARY KEY(profile, game_id, ply)
        );
        CREATE TABLE IF NOT EXISTS reports (
            attempt INTEGER PRIMARY KEY REFERENCES attempts, profile TEXT, data TEXT,
            complete INTEGER NOT NULL DEFAULT 1, updated_utc TEXT
        );
    """)
    if "complete" not in {row[1] for row in db.execute("PRAGMA table_info(reports)")}:
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE reports ADD COLUMN complete INTEGER NOT NULL DEFAULT 1")
            db.execute("ALTER TABLE reports ADD COLUMN updated_utc TEXT")
    session_columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
    if "current_attempt" not in session_columns:
        db.execute("ALTER TABLE sessions ADD COLUMN current_attempt INTEGER")
    if "started" not in session_columns:
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE sessions ADD COLUMN started TEXT")
            db.execute("ALTER TABLE sessions ADD COLUMN settings TEXT")
    if "session_id" not in {row[1] for row in db.execute("PRAGMA table_info(attempts)")}:
        # Upgrade the existing single-position exercises without rewriting answers.
        with db:
            db.execute("BEGIN")
            db.execute("ALTER TABLE attempts ADD COLUMN session_id INTEGER REFERENCES sessions")
            db.execute("""INSERT INTO sessions(id,count,mode,seconds,delayed)
                          SELECT id, 1, 'Untimed', 0, 0 FROM attempts""")
            db.execute("UPDATE attempts SET session_id=id")
            for game_id, pgn, black in db.execute("SELECT id, pgn, black FROM games"):
                index_game(db, game_id, chess.pgn.read_game(io.StringIO(pgn)), black)


def fetch(url: str, key: str) -> list:
    request = Request(url, headers={"User-Agent": "Chess ThinkTwice 64/0.2 (desktop trainer)"})
    with urlopen(request, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError("Unexpected archive format")
    return data[key]


def game_values(record: dict, player: str, start: int, stop: int):
    if record.get("rules") != "chess" or record.get("time_class") not in ("rapid", "classical"):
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
        if not re.fullmatch(r"/game/live/\d+", key):
            raise ValueError("Missing live game ID")
    code = game.headers.get("ECO", "")
    name = game.headers.get("Opening")
    if not name:
        link = game.headers.get("ECOUrl") or record.get("eco") or ""
        name = unquote(urlsplit(link).path.rstrip("/").split("/")[-1]).replace("-", " ")
    opening = f"{code} {name}".strip() or "Unknown"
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


def sync(db, player, start, stop, progress, cancelled):
    player = player.strip().casefold()
    if not player or player in (".", ".."):
        return "Enter a Chess.com username."
    base = f"https://api.chess.com/pub/player/{quote(player, safe='')}/games"
    counts = Counter()
    message = "Sync complete."
    now = datetime.now(timezone.utc).timestamp()
    archives = None
    try:
        progress("Reading archive list…")
        archives = fetch(base + "/archives", "archives")
        for index, url in enumerate(archives, 1):
            if cancelled():
                message = "Cancelled. Completed months were saved."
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
                    result = db.execute("""
                        INSERT INTO games(player, game_key, end_time, time_control, opening,
                                          opponent, black, plies, pgn)
                        VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(player, game_key) DO NOTHING
                    """, values)
                    if result.rowcount:
                        index_game(db, result.lastrowid, game, black)
                    counts["new" if result.rowcount else "existing"] += 1
                if complete:
                    db.execute("INSERT OR IGNORE INTO complete_months VALUES (?,?)", (player, label))
    except HTTPError as error:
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
        counts["failed"] += 1
        message = f"Could not read archives ({error}). Check your connection and retry Sync."
    totals = ", ".join(f"{counts[key]} {key}" for key in
                       ("new", "existing", "skipped", "unreadable", "failed"))
    return f"{message} {totals}."
