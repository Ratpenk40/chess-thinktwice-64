"""Historical results from closed sessions for one player."""
import json
from collections import Counter
from statistics import mean

from ctt64.library.sessions import CATEGORIES, PHASES
from .metrics import decision_metrics, decision_totals


def saved_object(raw) -> dict:
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except (ValueError, TypeError):
            pass
    return {}


def sampling_label(settings: dict) -> str:
    if "weights" not in settings and "bounds" not in settings:
        return "Legacy"
    weights, bounds = settings.get("weights"), settings.get("bounds")
    labels = ["Stratified" if weights else "Random"]
    if weights:
        if len(weights) == len(CATEGORIES) and len(set(weights.values())) == 1:
            labels.append("equal weights")
        else:
            labels.append(", ".join(f"{name} ×{w}" for name, w in weights.items() if w))
    if bounds:
        labels.append(f"{bounds[0]/100:g} to {bounds[1]/100:g} pawns")
    if (weights or bounds) and settings.get("engine", {}).get("screen"):
        labels.append(f"screen d{settings['engine']['screen']}")
    if settings.get("review"):
        labels.append("Review later")
    if settings.get("opening"):
        labels.append(settings["opening"])
    if settings.get("phases") and len(settings["phases"]) < len(PHASES):
        labels.append(", ".join(settings["phases"]))
    if settings.get("skip"):
        labels.append(f"skip {settings['skip']}")
    return " · ".join(labels)


def engine_label(profile: str) -> str:
    config = saved_object(profile)
    if not config:
        return "Unavailable"
    labels = [str(config.get("version") or "Unknown engine")]
    for key, unit in (("depth", "decision d"), ("continuation", "continuation d"),
                      ("lines", "lines "), ("threads", "threads "), ("hash", "hash MiB ")):
        if key in config:
            labels.append(f"{unit}{config[key]}")
    if config.get("max_seconds"):
        labels.append(f"max {config['max_seconds']} s per search")
    return " · ".join(labels)


def report_metrics(data):
    report = saved_object(data)
    if isinstance(report.get("legal"), int) and report["legal"] > 0:
        try:
            return decision_metrics(report), report["legal"]
        except (KeyError, IndexError, TypeError, ValueError, StopIteration, AttributeError):
            # Older incomplete reports may lack a final choice or its paths.
            pass
    return None, None


def statistics_rows(db, player: str) -> list[dict]:
    rows = []
    # A position can be seen in an unfinished session. Only its presentation counts.
    query = db.execute("""
        WITH seen AS (
            SELECT p.position_key, a.session_id, row_number() OVER (
                PARTITION BY p.position_key
                ORDER BY min(coalesce(a.first_seen_utc, datetime(s.started, 'utc'))), a.session_id
            ) - 1 AS prior
            FROM attempts a JOIN sessions s ON s.id=a.session_id
            JOIN positions p ON p.game_id=a.game_id AND p.ply=a.ply
            WHERE s.owner=? AND (a.first_seen_utc IS NOT NULL OR a.elapsed>0 OR a.status='submitted')
            GROUP BY p.position_key, a.session_id
        )
        SELECT a.session_id, date(s.started), a.status, g.opening, p.phase, a.thinking_seconds,
               r.data, coalesce(seen.prior, 0), s.settings, r.profile, g.time_class
        FROM timed_attempts a JOIN sessions s ON s.id=a.session_id
        JOIN games g ON g.id=a.game_id
        LEFT JOIN positions p ON p.game_id=a.game_id AND p.ply=a.ply
        LEFT JOIN seen ON seen.session_id=a.session_id AND seen.position_key=p.position_key
        LEFT JOIN reports r ON r.attempt=a.id AND r.complete=1 AND a.status='submitted'
        WHERE s.owner=? AND a.session_id NOT IN (
            SELECT session_id FROM attempts WHERE status='draft' AND session_id IS NOT NULL
        )
        ORDER BY a.id
    """, (player, player))
    for session, date, status, opening, phase, seconds, data, prior, raw, profile, speed in query:
        if not rows or rows[-1]["session"] != session:
            settings = saved_object(raw)
            try:
                sampling = sampling_label(settings)
            except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                sampling = "Legacy"
            calculation = "Legacy"
            if "strict" in settings:
                calculation = "Strict" if settings["strict"] else "Interactive"
        metrics, legal = report_metrics(data)
        rows.append(dict(session=session, date=date, status=status, opening=opening, time_class=speed,
                         phase=phase or "Unknown", seconds=seconds, prior=prior,
                         sampling=sampling, calculation=calculation, ranked=bool(settings.get("ranked")),
                         engine=engine_label(profile), metrics=metrics, legal=legal))
    # Sort the small summaries instead of asking SQLite to sort complete engine reports.
    rows.sort(key=lambda row: (row["date"] or "", row["session"]))
    return rows


def summarize(rows: list[dict]) -> dict:
    counts = Counter(row["status"] for row in rows)
    measured = [(row["legal"], row["metrics"]) for row in rows if row["metrics"] is not None]
    times = [row["seconds"] for row in rows if row["status"] == "submitted" and row["seconds"] is not None]
    result = dict(sessions=len({row["session"] for row in rows}), submitted=counts["submitted"],
                  skipped=counts["skipped"], cancelled=counts["cancelled"], analysed=len(measured),
                  pending=counts["submitted"] - len(measured), unknown_time=counts["submitted"] - len(times))
    result["seconds"] = (mean(times) if times else None, len(times))
    result.update(decision_totals(measured))
    return result
