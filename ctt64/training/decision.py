import io
import json
import sqlite3
from datetime import date

import chess.pgn

from ctt64.library.sessions import LOCAL_PGN
from ctt64.library.sync import export_pgn


def game_heading(db, attempt: int) -> str:
    end, player, opponent, black, game_id = db.execute("""
        SELECT end_time, player, opponent, black, game_id
        FROM games JOIN attempts ON games.id=game_id WHERE attempts.id=?
    """, (attempt,)).fetchone()
    headers = chess.pgn.read_headers(io.StringIO(export_pgn(db, game_id)))
    if player == LOCAL_PGN:
        side = "Black" if black else "White"
        player = headers.get(side, "?")
        if player == "?":
            player = side
        if opponent == "?":
            opponent = "White" if black else "Black"
        day = headers.get("Date", "?")
        played = day.replace(".", "-") if "?" not in day else "Date unknown"
    else:
        played = date.fromtimestamp(end)

    def rating(tag):
        value = headers.get(tag, "").strip()
        return value if value.isdecimal() and value != "0" else "—"

    white_elo, black_elo = rating("WhiteElo"), rating("BlackElo")
    own, other = (black_elo, white_elo) if black else (white_elo, black_elo)
    return f"{played}   ·   {player} ({own}) vs {opponent} ({other})"


def position(db, attempt: int) -> chess.Board:
    pgn, ply = db.execute("""
        SELECT pgn, ply FROM attempts JOIN games ON games.id=attempts.game_id
        WHERE attempts.id=?
    """, (attempt,)).fetchone()
    game = chess.pgn.read_game(io.StringIO(pgn))
    board = game.board()
    for move in game.mainline_moves():
        if board.ply() == ply:
            break
        board.push(move)
    return board


def context(board: chess.Board, count: int) -> str:
    if not count or not board.move_stack:
        return "No preceding moves"
    previous = board.copy()
    moves = board.move_stack[-2 * count:]
    for _ in moves:
        previous.pop()
    return previous.variation_san(moves)


def play(board: chess.Board, san: str, location: str) -> None:
    if board.is_game_over():
        raise ValueError(f"{location}: game already over before {san}.")
    try:
        move = board.parse_san(san)
    except ValueError:
        raise ValueError(f"{location}: invalid or ambiguous move '{san}'.") from None
    if not move:
        raise ValueError(f"{location}: null moves are not allowed.")
    board.push(move)


def blank(candidate: dict) -> bool:
    return not (candidate["move"].strip() or candidate["reason"].strip() or
                any(text.strip() for line in candidate["lines"] for text in line))


def validate(board: chess.Board, candidates: list, *, ranked=False) -> None:
    if sum(candidate["final"] for candidate in candidates) != 1:
        raise ValueError("Select one final decision.")
    if ranked and (len(candidates) > 5 or not candidates[0]["final"]):
        raise ValueError("Rank up to 5 candidates with your decision first.")
    seen = set()
    for number, candidate in enumerate(candidates, 1):
        label = f"Candidate {number}"
        move = candidate["move"].strip()
        if not move:
            if candidate["final"] or not blank(candidate):
                raise ValueError(f"{label}: enter a move.")
            continue

        after = board.copy()
        play(after, move, label)
        if ranked and after.peek() in seen:
            raise ValueError(f"{label}: add replies to the existing candidate for this move.")
        seen.add(after.peek())
        if ranked and len(candidate["lines"]) > 3:
            raise ValueError(f"{label}: use up to 3 continuations.")
        for row, (line, comment) in enumerate(candidate["lines"], 1):
            location = f"{label}, line {row}"
            if comment.strip() and not line.strip():
                raise ValueError(f"{location}: enter the reply.")
            continuation = after.copy()
            for index, san in enumerate(line.split(), 1):
                if ranked and index >= 10:
                    raise ValueError(f"{location}: limit of 10 plies including the candidate.")
                play(continuation, san, f"{location}, move {index}")


def load(db: sqlite3.Connection, attempt: int):
    row = db.execute("SELECT candidates, thinking_seconds, status FROM timed_attempts WHERE id=?",
                     (attempt,)).fetchone()
    return json.loads(row[0]), row[1], row[2]


def validate_answer(db, attempt, candidates):
    settings, = db.execute("""SELECT settings FROM sessions JOIN attempts ON session_id=sessions.id
                              WHERE attempts.id=?""", (attempt,)).fetchone()
    validate(position(db, attempt), candidates, ranked=json.loads(settings or "{}").get("ranked", False))


def save(db, attempt: int, candidates: list, elapsed: float, status: str, *, paper=False) -> bool:
    if status == "submitted":
        validate_answer(db, attempt, candidates)
    column = "paper_seconds" if paper else "elapsed"
    if paper and elapsed == 0:
        elapsed = None
    with db:
        result = db.execute(f"""
            UPDATE attempts SET candidates=?, {column}=?, status=?,
                finished_utc=CASE WHEN ? != 'draft' THEN datetime('now') END
            WHERE id=? AND status='draft' AND session_id IN (SELECT id FROM sessions WHERE paper=?)
        """, (json.dumps(candidates), elapsed, status, status, attempt, paper))
    return result.rowcount == 1


def submit_exam(db: sqlite3.Connection, attempts: list[int], confirm) -> bool:
    updates = []
    skipped = missing = 0
    total_seconds = None
    for number, attempt in enumerate(attempts, 1):
        raw, seconds = db.execute(
            "SELECT candidates, thinking_seconds FROM timed_attempts WHERE id=?", (attempt,)).fetchone()
        if seconds is not None:
            total_seconds = (total_seconds or 0) + seconds
        try:
            cards = json.loads(raw)
            if all(blank(card) for card in cards):
                skipped += 1
                status = "skipped"
            else:
                validate_answer(db, attempt, cards)
                status = "submitted"
                if seconds is None:
                    missing += 1
        except ValueError as error:
            raise ValueError(f"Position {number}: {error}") from error
        updates.append((status, attempt, raw))

    if not confirm(submitted=len(updates) - skipped, skipped=skipped,
                   total_seconds=total_seconds, missing=missing):
        return False

    # Lock only the exact drafts reviewed before confirmation, in one transaction.
    with db:
        result = db.executemany("""
            UPDATE attempts SET status=?, finished_utc=datetime('now')
            WHERE id=? AND candidates=? AND status='draft'
        """, updates)
        if result.rowcount != len(updates):
            raise sqlite3.Error("The exam changed in another window. Reopen it and try again.")
    return True
