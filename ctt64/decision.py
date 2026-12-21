import io
import json
import sqlite3

import chess.pgn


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


def validate(board: chess.Board, candidates: list) -> None:
    if sum(candidate["final"] for candidate in candidates) != 1:
        raise ValueError("Select one final decision.")
    for number, candidate in enumerate(candidates, 1):
        label = f"Candidate {number}"
        move = candidate["move"].strip()
        if not move:
            if candidate["final"] or not blank(candidate):
                raise ValueError(f"{label}: enter a move.")
            continue

        after = board.copy()
        play(after, move, label)
        for row, (line, comment) in enumerate(candidate["lines"], 1):
            location = f"{label}, line {row}"
            if comment.strip() and not line.strip():
                raise ValueError(f"{location}: enter the reply.")
            continuation = after.copy()
            for index, san in enumerate(line.split(), 1):
                play(continuation, san, f"{location}, move {index}")


def load(db: sqlite3.Connection, attempt: int):
    row = db.execute("SELECT candidates, elapsed, status FROM attempts WHERE id=?",
                     (attempt,)).fetchone()
    return json.loads(row[0]), row[1], row[2]


def save(db, attempt: int, candidates: list, elapsed: float, status: str) -> bool:
    if status == "submitted":
        validate(position(db, attempt), candidates)
    with db:
        result = db.execute("""
            UPDATE attempts SET candidates=?, elapsed=?, status=?
            WHERE id=? AND status='draft'
        """, (json.dumps(candidates), elapsed, status, attempt))
    return result.rowcount == 1
