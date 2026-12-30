import json
import random
import sys

import chess

from ctt64.analysis.metrics import loss, numeric
from .collections import LOCAL_PGN, is_local
from .time_controls import TIME_CLASSES


PHASES = ("Opening", "Middlegame", "Endgame")
MODES = ("Shared", "Per position", "Untimed")
CATEGORIES = ("Blunder", "Missed opportunity", "Difficult defence", "Critical decision", "Several options", "Other")


def category(best, second, actual):
    missed = loss(best, actual)
    if missed is not None and missed >= 100:
        return "Blunder" if missed >= 200 else "Missed opportunity"
    if not numeric(best) or not numeric(second):
        return "Other"
    gap = best - second
    if gap >= 80:
        return "Difficult defence" if best < -50 else "Critical decision"
    return "Several options" if gap <= 20 else "Other"


def position_key(board: chess.Board) -> str:
    return board.fen(en_passant="legal").rsplit(" ", 2)[0]


def encounter_text(db, player, session, board):
    # Older attempts can have an answer or elapsed time but no first-seen timestamp.
    count, = db.execute("""
        SELECT count(DISTINCT session_id) FROM attempts
        JOIN positions USING (game_id, ply) JOIN sessions ON sessions.id=attempts.session_id
        WHERE owner=? AND session_id!=? AND position_key=?
          AND (first_seen_utc IS NOT NULL OR elapsed>0 OR status='submitted')
    """, (player, session, position_key(board))).fetchone()
    if not count:
        return "First encounter"
    return f"Seen in {count} other session" + ("s" if count > 1 else "")


def phase(board: chess.Board) -> str:
    material = sum(value * chess.popcount(pieces) for value, pieces in (
        (9, board.queens), (5, board.rooks), (3, board.bishops | board.knights)
    ))
    if material <= 20:
        return "Endgame"
    return "Opening" if board.fullmove_number <= 15 else "Middlegame"


def index_game(db, game_id, game, black):
    board = game.board()
    player_color = chess.BLACK if black else chess.WHITE
    rows = []
    for move in game.mainline_moves():
        if board.turn == player_color:
            rows.append((game_id, board.ply(), position_key(board), phase(board)))
        board.push(move)
    db.executemany("INSERT INTO positions VALUES (?,?,?,?)", rows)


def set_games_excluded(db, player: str, game_ids, excluded: bool):
    with db:
        db.executemany("UPDATE games SET excluded=? WHERE player=? AND id=?",
                       ((excluded, player, game_id) for game_id in game_ids))


def eligible(db, player, start, stop, opening, skip, phases=PHASES, review=False, speeds=TIME_CLASSES):
    # Undated PGNs belong only in searches without a date filter.
    require_date = is_local(player) and (start, stop) != (-sys.maxsize, sys.maxsize)
    rows = db.execute(f"""
        SELECT game_id, ply, position_key, phase FROM positions JOIN games ON games.id=game_id
        WHERE player=? AND excluded=0 AND end_time>=? AND end_time<? AND instr(lower(opening), lower(?))
        AND ply >= 2 * ? AND (NOT ? OR end_time != 0)
        AND time_class IN ({','.join('?' for _ in speeds)})
    """, (player, start, stop, opening.strip(), skip, require_date, *speeds))
    flags = set(db.execute("SELECT position_key, flag FROM flags WHERE player=?", (player,)))
    games = {}
    for game_id, ply, key, stage in rows:
        if stage not in phases or (key, "Exclude") in flags:
            continue
        if review and (key, "Review later") not in flags:
            continue
        games.setdefault(game_id, []).append((ply, key))
    return games


def draw(games: dict, count: int, seed=None, labels=None, weights=None) -> list:
    if count < 1:
        raise ValueError("Choose at least one position.")
    rng = random.Random(seed)
    if weights is None:
        weights = {"Random": 1}
    if not any(weights.values()) or min(weights.values()) < 0:
        raise ValueError("Choose at least one positive weight and no negative weights.")
    pools = {name: [] for name, weight in weights.items() if weight}
    for game, moves in games.items():
        for ply, key in moves:
            label = labels.get((game, ply)) if labels is not None else "Random"
            if label in pools:
                pools[label].append((game, ply, key))
    for pool in pools.values():
        rng.shuffle(pool)
    used_games, used_keys = set(), set()
    selected = []
    # Reallocate only unfilled slots after each pass, excluding exhausted groups.
    while pools and len(selected) < count:
        remaining = count - len(selected)
        total = sum(weights[name] for name in pools)
        quota = {name: remaining * weights[name] // total for name in pools}
        order = list(pools)
        rng.shuffle(order)
        order.sort(key=lambda name: remaining * weights[name] % total, reverse=True)
        for name in order[:remaining - sum(quota.values())]:
            quota[name] += 1
        for name in sorted(order, key=lambda name: len(pools[name])):
            pool = pools[name]
            while pool and quota[name]:
                game, ply, key = pool.pop()
                if game in used_games or key in used_keys:
                    continue
                selected.append((game, ply))
                used_games.add(game)
                used_keys.add(key)
                quota[name] -= 1
            if not pool:
                del pools[name]
    rng.shuffle(selected)
    return selected


def start_session(db, selected, mode, seconds, delayed, settings=None):
    if not selected or mode not in MODES or (mode != "Untimed" and seconds <= 0):
        raise ValueError("Choose a positive count and a positive timed duration.")
    with db:
        session = db.execute("""
            INSERT INTO sessions(count, mode, seconds, delayed, started, settings, owner)
            VALUES (?,?,?,?,datetime('now','localtime'),?,(SELECT player FROM games WHERE id=?))
        """, (len(selected), mode, seconds if mode != "Untimed" else 0, delayed,
              json.dumps(settings or {}), selected[0][0])).lastrowid
        db.executemany("INSERT INTO attempts(session_id, game_id, ply) VALUES (?,?,?)",
                       [(session, game, ply) for game, ply in selected])
        return db.execute("SELECT min(id) FROM attempts WHERE session_id=?", (session,)).fetchone()[0]


def clock_text(mode: str, seconds: int, prior: float, elapsed: float) -> str:
    spent = int(elapsed + (prior if mode == "Shared" else 0))
    remaining = spent if mode == "Untimed" else seconds - spent
    minutes, seconds = divmod(abs(remaining), 60)
    overtime = "+" if mode != "Untimed" and remaining <= 0 else ""
    return f"{overtime}{minutes:02}:{seconds:02}"
