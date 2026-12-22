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


def fraction(values):
    known = [value for value in values if value is not None]
    return f"{sum(known)}/{len(known)}" if known else "Unavailable (0)"


def summary(reports):
    return summary_from_metrics([(report["legal"], decision_metrics(report)) for report in reports])


def summary_from_metrics(decisions: list[tuple[int, dict]]) -> str:
    results = [metrics for _, metrics in decisions]
    lines = []
    for key, label in (("loss", "Mean decision loss"), ("change", "Mean change from game")):
        values = [row[key] for row in results if row[key] is not None]
        value = "Unavailable"
        if values:
            value = f"{mean(values):+.1f} cp" if key == "change" else f"{mean(values):.1f} cp"
        lines.append(f"{label}   {value}   ({len(values)} measured)")
    for k in (1, 3, 5):
        short = sum(legal < k for legal, _ in decisions)
        hits = fraction([row[k] for row in results])
        note = f"   ·   {short} with fewer than {k} choices" if short else ""
        lines.append(f"Top {k}   {hits}{note}")
    lines.append("Within 30 cp of best (provisional)")
    for key, label in (("player", "Subsequent player moves"), ("opponent", "Opponent replies")):
        moves = [value for row in results for value in row[key]]
        lines.append(f"{label}   {fraction(moves)}")
    first = [row["anticipated"] for row in results]
    lines.append(f"Anticipated a strong first reply   {fraction(first)}")
    return "\n".join(lines)


def time_text(seconds, signed=False):
    sign = ("+" if seconds >= 0 else "−") if signed else ""
    minutes, seconds = divmod(int(abs(seconds)), 60)
    return f"{sign}{minutes:02}:{seconds:02}"


def session_time_text(total_seconds, missing: int) -> str:
    duration = time_text(total_seconds) if total_seconds is not None else "Unknown"
    return f"{duration} ({missing} missing)" if missing else duration
