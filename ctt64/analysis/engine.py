import io
import json
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

import chess.engine
import chess.pgn
from PySide6.QtCore import QCoreApplication, QStandardPaths, QThread, Signal

from ctt64.library.sessions import category
from ctt64.training.decision import load
from .metrics import decision_metrics, loss, player_score


def stockfish_path():
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    return folder / "engines" / "sf_19" / "stockfish-windows-x86-64-universal.exe"


def default_engine():
    executable = stockfish_path()
    return str(executable) if executable.is_file() else ""


def options(db):
    row = db.execute("SELECT settings FROM engine_options").fetchone()
    settings = json.loads(row[0]) if row else dict(screen=10, threads=1, hash=128, lines=5)
    if "continuation" not in settings:
        # Upgrade the former single-depth default, retaining custom root depths.
        if settings.get("correction", 18) == 18:
            settings["correction"] = 14
        settings["continuation"] = min(11, settings["correction"])
    if not settings.get("path"):
        settings["path"] = default_engine()
    settings.setdefault("max_seconds", 0)
    return settings


def profile(db, settings, stage, version=None):
    path = Path(settings["path"])
    stat = path.stat()
    binary = json.dumps([str(path.resolve()), stat.st_size, stat.st_mtime_ns])
    if version is None:
        row = db.execute("SELECT version FROM engines WHERE binary=?", (binary,)).fetchone()
        version = row[0] if row else None
    else:
        with db:
            db.execute("INSERT OR REPLACE INTO engines VALUES (?,?)", (binary, version))
    config = dict(binary=binary, version=version, stage=stage, depth=settings[stage],
                  threads=settings["threads"], hash=settings["hash"],
                  lines=2 if stage == "screen" else settings["lines"])
    if stage == "correction":
        config["continuation"] = settings["continuation"]
        if settings.get("max_seconds"):
            config["max_seconds"] = settings["max_seconds"]
    return json.dumps(config, sort_keys=True)


def screening(db, settings, player):
    if not settings["path"]:
        return {}
    try:
        key = profile(db, settings, "screen")
    except OSError:
        return {}
    return {(game, ply): (score, label) for game, ply, score, label in db.execute("""
        SELECT game_id, ply, score, category FROM screened JOIN games ON games.id=game_id
        WHERE profile=? AND player=?
    """, (key, player))}


class Analysis:
    """Search one game decision and its continuations with the same engine settings."""

    def __init__(self, db, engine, key, game_id, ply, cancelled):
        self.db = db
        self.engine = engine
        self.key = key
        self.settings = json.loads(key)
        self.game_id = game_id
        self.ply = ply
        self.cancelled = cancelled
        self.checkpoint = None
        pgn = db.execute("SELECT pgn FROM games WHERE id=?", (game_id,)).fetchone()[0]
        game = chess.pgn.read_game(io.StringIO(pgn))
        moves = list(game.mainline_moves())
        self.root = game.board()
        for move in moves[:ply]:
            self.root.push(move)
        self.actual = [move.uci() for move in moves[ply:]]

    def search(self, board, forced=""):
        if self.cancelled():
            raise InterruptedError()
        path = " ".join(move.uci() for move in board.move_stack[self.ply:])
        args = (self.key, self.game_id, self.ply, path, forced)
        cached = self.db.execute("""
            SELECT lines FROM searches WHERE profile=? AND game_id=? AND ply=? AND path=? AND forced=?
        """, args).fetchone()
        if cached:
            return json.loads(cached[0])
        if self.engine is None:
            # Reconstruct an in-progress comparison from finished searches only.
            return []
        depth = self.settings["continuation"] if path else self.settings["depth"]
        limit = chess.engine.Limit(depth=depth, time=self.settings.get("max_seconds"))
        count = 1 if forced else min(board.legal_moves.count(), self.settings["lines"])
        infos = self.engine.analyse(board, limit, multipv=count,
                                    root_moves=[board.parse_uci(forced)] if forced else None)
        if self.cancelled():
            raise InterruptedError()
        lines = []
        for info in infos:
            if info.get("pv") and "score" in info:
                lines.append(dict(score=player_score(info["score"], self.root.turn),
                                  pv=[move.uci() for move in info["pv"]]))
        if not lines or (forced and lines[0]["pv"][0] != forced):
            raise ValueError("Stockfish returned no usable line. Check the engine and retry.")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO searches VALUES (?,?,?,?,?,?)",
                            (*args, json.dumps(lines)))
        if self.checkpoint:
            self.checkpoint()
        return lines

    def move_score(self, board, lines, move):
        for line in lines:
            if line["pv"][0] == move:
                return line["score"]
        forced = self.search(board, move)
        return forced[0]["score"] if forced else None

    def screen(self):
        lines = self.search(self.root)
        best = lines[0]["score"]
        second = lines[1]["score"] if len(lines) > 1 else None
        actual = self.move_score(self.root, lines, self.actual[0])
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO screened VALUES (?,?,?,?,?,?)",
                            (self.key, self.game_id, self.ply, best, category(best, second, actual),
                             loss(best, actual)))

    def path(self, moves, progress=None, label=""):
        board = self.root.copy()
        lines = self.search(board)
        score = lines[0]["score"] if lines else None
        points = [dict(fen=board.fen(), score=score, san="Start", loss=None)]
        for index, move in enumerate(moves, 1):
            if progress:
                progress(f"{label} · half-move {index}/{len(moves)}")
            san = board.san(board.parse_uci(move))
            played = self.move_score(board, lines, move)
            cost = loss(score, played, board.turn == self.root.turn)
            board.push_uci(move)
            outcome = board.outcome()
            if outcome:
                score = 0 if outcome.winner is None else ("White" if outcome.winner else "Black") + " wins"
            else:
                lines = self.search(board)
                score = lines[0]["score"] if lines else None
            points.append(dict(fen=board.fen(), uci=move, san=san, score=score, loss=cost,
                               terminal=outcome.result() if outcome else ""))
            if outcome:
                break
        return points

    def correction(self, candidates, progress=None):
        ranked = self.search(self.root)
        actual = self.actual[0]
        report = dict(best=ranked[0]["score"] if ranked else None, legal=self.root.legal_moves.count(),
                      ranking=[line["pv"][0] for line in ranked], engine_lines=ranked, actual=actual,
                      game_score=self.move_score(self.root, ranked, actual), choices=[], paths={})
        paths = {}
        horizon = 8
        for number, candidate in enumerate(candidates, 1):
            if not candidate["move"].strip():
                continue
            board = self.root.copy()
            move = board.push_san(candidate["move"].strip()).uci()
            prefix = f"Candidate {number}"
            choice = dict(index=number - 1, move=move, final=candidate["final"], lines=[], reply=prefix + " + best play",
                          score=self.move_score(self.root, ranked, move))
            report["choices"].append(choice)
            for index, (text, comment) in enumerate(candidate["lines"], 1):
                if not text.strip():
                    continue
                branch = board.copy()
                moves = [move] + [branch.push_san(token).uci() for token in text.split()]
                horizon = max(horizon, len(moves))
                name = f"{prefix}, line {index}"
                paths[name] = moves
                choice["lines"].append(name)
            if not choice["lines"]:
                paths[prefix] = [move]
                choice["lines"].append(prefix)
            replies = [] if board.is_game_over() else self.search(board)
            paths[choice["reply"]] = [move] + (replies[0]["pv"] if replies else [])
        paths["Best play"] = ranked[0]["pv"] if ranked else []
        paths["Original game"] = self.actual
        for index, (name, moves) in enumerate(paths.items(), 1):
            label = f"Line {index}/{len(paths)} · {name}"
            report["paths"][name] = self.path(moves[:horizon], progress, label)
        return report


def saved_comparison(db, attempt: int, *, active_profile=None):
    """Open completed history, or read an update for the active search only."""
    row = db.execute("SELECT profile, data, complete FROM reports WHERE attempt=?", (attempt,)).fetchone()
    if not row:
        return None
    key, data, complete = row
    if active_profile is None and not complete:
        return None
    if active_profile is not None and key != active_profile:
        return None

    report = json.loads(data)
    if complete and "engine_lines" not in report:
        # Older comparisons kept the ranked root lines only in the search cache.
        cached = db.execute("""
            SELECT lines FROM searches JOIN attempts USING (game_id, ply)
            WHERE attempts.id=? AND profile=? AND path='' AND forced=''
        """, (attempt, key)).fetchone()
        if cached:
            report["engine_lines"] = json.loads(cached[0])
    return json.loads(key), report


def comparison_preview(db, key: str, target: tuple[int, int], answers: list):
    # Completed searches can be newer than the worker's last saved checkpoint.
    cached = Analysis(db, None, key, *target, cancelled=lambda: False)
    return cached.settings, cached.correction(answers)


class EngineTask(QThread):
    progress = Signal(str)
    updated = Signal()

    def __init__(self, path, settings, targets, attempt=None, draft=None):
        super().__init__()
        self.path = path
        self.settings = settings
        self.targets = targets
        self.attempt = attempt
        self.draft = draft
        self.engine = None
        self.key = None
        self.completed_report = None
        self.message = ""

    def cancel(self):
        self.requestInterruption()
        if self.engine:
            self.engine.close()

    def shutdown(self):
        self.cancel()
        self.wait()

    def stop(self):
        if self.isRunning():
            # Never block a closing window on the engine's UCI startup or shutdown.
            app = QCoreApplication.instance()
            self.setParent(app)
            self.finished.connect(self.deleteLater)
            app.aboutToQuit.connect(self.wait)
            self.cancel()

    def run(self):
        try:
            path = self.settings["path"]
            if not path or not Path(path).is_file():
                raise ValueError("Select a local Stockfish executable in engine settings.")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.engine = chess.engine.SimpleEngine.popen_uci(path, creationflags=flags)
            if self.isInterruptionRequested():
                return
            with closing(sqlite3.connect(self.path)) as db:
                self.analyse(db)
            self.message = "Analysis complete."
        except (OSError, ValueError, sqlite3.Error, chess.engine.EngineError, TimeoutError) as error:
            self.message = f"Analysis stopped. Check Stockfish settings and retry. {error}"
        finally:
            if self.engine:
                self.engine.close()
            if self.isInterruptionRequested():
                self.message = "Cancelled. Completed searches are saved."

    def analyse(self, db):
        stage = "correction" if self.attempt or self.draft is not None else "screen"
        settings = self.settings
        version = self.engine.id["name"]
        self.key = profile(db, settings, stage, version)
        configuration = {"Threads": settings["threads"], "Hash": settings["hash"]}
        lines = 2 if stage == "screen" else settings["lines"]
        for name, value in {**configuration, "MultiPV": lines}.items():
            option = self.engine.options.get(name)
            if not option or not option.min <= value <= option.max:
                limits = f"{option.min} to {option.max}" if option else "unsupported"
                raise ValueError(f"{name} for {version}: {limits}")
        self.engine.configure(configuration)
        for index, (game_id, ply) in enumerate(self.targets, 1):
            if self.isInterruptionRequested():
                return
            analysis = Analysis(db, self.engine, self.key, game_id, ply, self.isInterruptionRequested)
            if self.draft is not None:
                # Only the individual searches are cached. Drafts never become reports.
                analysis.correction(self.draft)
            elif self.attempt:
                candidates, _, status = load(db, self.attempt)
                if status not in ("submitted", "skipped"):
                    raise ValueError("Finish the decision before comparing.")
                answers = candidates if status == "submitted" else []
                cached = Analysis(db, None, self.key, game_id, ply, self.isInterruptionRequested)
                last_update = None

                def checkpoint():
                    nonlocal last_update
                    now = time.monotonic()
                    if last_update is None or now - last_update >= 0.5:
                        self.save_report(db, cached.correction(answers), False)
                        last_update = now

                analysis.checkpoint = checkpoint
                report = analysis.correction(answers, self.progress.emit)
                self.save_report(db, report, True)
            else:
                self.progress.emit(f"Screening position {index} of {len(self.targets)}")
                analysis.screen()
                if index % settings.get("batch", 50) == 0 and index < len(self.targets):
                    self.updated.emit()

    def save_report(self, db, report, complete):
        if complete and report["choices"]:
            report["metrics"] = decision_metrics(report)
        data = json.dumps(report)
        with db:
            db.execute("""
                INSERT INTO reports(attempt, profile, data, complete, updated_utc)
                VALUES (?,?,?,?,datetime('now'))
                ON CONFLICT(attempt) DO UPDATE SET profile=excluded.profile, data=excluded.data,
                    complete=excluded.complete, updated_utc=excluded.updated_utc
                WHERE reports.complete=0
            """, (self.attempt, self.key, data, complete))
        if complete:
            # Use the same metric keys as saved history, even for a temporary rerun.
            self.completed_report = json.loads(data)
        self.updated.emit()
