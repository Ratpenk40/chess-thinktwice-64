from statistics import mean

import chess.engine


def player_score(score, color: chess.Color):
    relative = score.pov(color)
    if not relative.is_mate():
        return relative.score()
    mate = relative.mate()
    winner = color if relative > chess.engine.Cp(0) else not color
    return f"{'White' if winner else 'Black'} mates in {abs(mate)}"


def numeric(score):
    return isinstance(score, (int, float))


def score_text(score):
    if numeric(score):
        return f"{score / 100:+.2f}"
    return score or "Pending"


def loss(best, played, player_turn=True):
    if numeric(best) and numeric(played):
        return max(0, best - played if player_turn else played - best)


def decision_metrics(report):
    final = next(choice for choice in report["choices"] if choice["final"])
    candidate, actual = final["score"], report["game_score"]
    result = {"loss": loss(report["best"], candidate), "change": None}
    if numeric(candidate) and numeric(actual):
        result["change"] = candidate - actual
    ranks = list(dict.fromkeys(report["ranking"]))
    for k in (1, 3, 5):
        required = min(k, report["legal"])
        result[k] = final["move"] in ranks[:required] if len(ranks) >= required else None

    moves = {choice["move"] for choice in report["choices"] if choice.get("move")}
    result["candidate_count"] = len(moves)
    result["considered"] = ranks[0] in moves if ranks else None
    scores = [choice.get("score") for choice in report["choices"]]
    best_candidate = max(scores) if all(map(numeric, scores)) else None
    result["selected_best"] = candidate == best_candidate if best_candidate is not None else None
    result["generation_loss"] = loss(report["best"], best_candidate)
    result["ranking_loss"] = loss(best_candidate, candidate)

    # One edge per distinct prefix, even if several continuations share it.
    seen = set()
    result.update(player=[], opponent=[], first=[])
    for name in final["lines"]:
        prefix = []
        for ply, point in enumerate(report["paths"][name][1:], 1):
            prefix.append(point["uci"])
            if ply == 1 or tuple(prefix) in seen:
                continue
            seen.add(tuple(prefix))
            within = None if point["loss"] is None else point["loss"] <= 30
            result["player" if ply % 2 else "opponent"].append(within)
            if ply == 2:
                result["first"].append(within)
    first = result["first"]
    result["anticipated"] = None
    if True in first or (first and None not in first):
        result["anticipated"] = any(first)
    return result


def decision_totals(decisions: list[tuple[int, dict]]) -> dict:
    """Aggregate analysed decisions, keeping a separate sample for each measure."""
    measured = [metrics for _, metrics in decisions]
    totals = {}
    for key in ("loss", "change", "generation_loss", "ranking_loss"):
        values = [m[key] for m in measured if m[key] is not None]
        totals[key] = (mean(values) if values else None, len(values))

    def hits(values):
        known = [value for value in values if value is not None]
        return sum(known), len(known)

    for key in (1, 3, 5, "considered", "selected_best", "anticipated"):
        totals[key] = hits(m[key] for m in measured)
    totals["multi_selected_best"] = hits(m["selected_best"] for m in measured if m["candidate_count"] > 1)
    for key in ("player", "opponent"):
        totals[key] = hits(move for m in measured for move in m[key])
    for k in (3, 5):
        totals[f"fewer_{k}"] = sum(legal < k for legal, _ in decisions)
    return totals


def summary(reports):
    return summary_from_metrics([(report["legal"], decision_metrics(report)) for report in reports])


def summary_from_metrics(decisions: list[tuple[int, dict]]) -> str:
    totals = decision_totals(decisions)

    def fraction(key):
        hits, count = totals[key]
        return f"{hits}/{count}" if count else "Unavailable (0)"

    lines = []
    for key, label in (("loss", "Mean decision loss"), ("change", "Mean change from game")):
        average, count = totals[key]
        value = "Unavailable"
        if average is not None:
            value = f"{average:+.1f} cp" if key == "change" else f"{average:.1f} cp"
        lines.append(f"{label}   {value}   ({count} measured)")
    for k in (1, 3, 5):
        short = totals.get(f"fewer_{k}", 0)
        note = f"   ·   {short} with fewer than {k} choices" if short else ""
        lines.append(f"Top {k}   {fraction(k)}{note}")
    lines.append("Within 30 cp of best (provisional)")
    for key, label in (("player", "Subsequent player moves"), ("opponent", "Opponent replies")):
        lines.append(f"{label}   {fraction(key)}")
    lines.append(f"Anticipated a strong first reply   {fraction('anticipated')}")
    return "\n".join(lines)


def time_text(seconds, signed=False):
    sign = ("+" if seconds >= 0 else "−") if signed else ""
    minutes, seconds = divmod(int(abs(seconds)), 60)
    return f"{sign}{minutes:02}:{seconds:02}"


def session_time_text(total_seconds, missing: int) -> str:
    duration = time_text(total_seconds) if total_seconds is not None else "Unknown"
    return f"{duration} ({missing} missing)" if missing else duration
