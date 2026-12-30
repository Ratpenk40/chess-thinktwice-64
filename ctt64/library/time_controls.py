"""Classify PGN clocks separately from the player's training clock."""

import re


TIME_CLASSES = ("bullet", "blitz", "rapid", "classical", "daily")
DEFAULT_CLASSES = ("rapid", "classical")


def classify(headers) -> tuple[str, str]:
    explicit = headers.get("TimeClass", "").strip().lower()
    if explicit in TIME_CLASSES:
        return explicit, "pgn"
    control = headers.get("TimeControl", "").strip()
    if re.fullmatch(r"1/\d+", control) and int(control[2:]) >= 86400:
        return "daily", "inferred"
    # Count 40 increments, including any full periods played before move 40.
    seconds, remaining = 0, 40
    for stage in control.split(":"):
        match = re.fullmatch(r"(?:(\d+)/)?(\d+)(?:\+(\d+))?", stage)
        if not match:
            return "classical", "default"
        moves, base, increment = (int(value or 0) for value in match.groups())
        if not base and not increment:
            return "classical", "default"
        if remaining:
            seconds += base + min(moves or remaining, remaining) * increment
            remaining = max(0, remaining - (moves or remaining))
    if seconds < 180:
        return "bullet", "inferred"
    if seconds < 600:
        return "blitz", "inferred"
    if seconds < 3600:
        return "rapid", "inferred"
    return "classical", "inferred"
