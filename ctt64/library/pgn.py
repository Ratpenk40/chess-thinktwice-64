"""Read local games and apply descriptive tag corrections without changing moves."""

import io
import re

import chess.pgn

from .time_controls import TIME_CLASSES


FIELDS = {"Date": "Date (YYYY-MM-DD)", "Event": "Event", "Site": "Location", "Round": "Round",
          "White": "White", "WhiteElo": "White Elo", "Black": "Black", "BlackElo": "Black Elo",
          "Result": "Result", "TimeControl": "Time control", "TimeClass": "Time class"}
RESULTS = ("*", "1-0", "0-1", "1/2-1/2")


def game_texts(text):
    """Keep the original annotations and side lines in each game of a file."""
    text = text.lstrip("\ufeff")
    stream = io.StringIO(text)
    while True:
        start = stream.tell()
        headers = chess.pgn.read_headers(stream)
        if headers is None:
            break
        yield headers, text[start:stream.tell()].strip()


def read_game(text):
    stream = io.StringIO(text)
    game = chess.pgn.read_game(stream)
    if not game or game.errors or not game.next() or any(not move for move in game.mainline_moves()):
        raise ValueError("Paste a PGN with legal moves from a standard game.")
    if chess.pgn.read_game(stream) is not None:
        raise ValueError("Paste one game at a time.")
    if (game.headers.variant() != chess.Board or game.headers.is_chess960()
            or game.board().fen() != chess.STARTING_FEN):
        raise ValueError("Use standard chess from the normal starting position.")
    return game


def corrected_pgn(text, changes):
    if not changes:
        return text
    for tag, value in changes.items():
        if tag not in FIELDS or any(c in value for c in '"\r\n'):
            raise ValueError("Use a single line without double quotes for each field.")
        if tag in ("WhiteElo", "BlackElo") and value and not value.isdecimal():
            raise ValueError("Enter numeric ratings or leave them blank.")
        if tag == "TimeClass" and value and value.lower() not in TIME_CLASSES:
            raise ValueError("Choose a supported time class.")
        if tag == "Result" and value not in RESULTS:
            raise ValueError("Choose a valid result.")

    # Replace only the header block. Leave comments, variations and notation intact.
    lines = text.splitlines(keepends=True)
    tags = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if line.lstrip().startswith(("%", ";")):
            tags.append(line.rstrip())
            continue
        if not line.lstrip().startswith("["):
            break
        if line.lstrip().split()[0][1:] not in changes:
            tags.append(line.strip())
    else:
        raise ValueError("Paste a PGN with moves.")
    tags.extend(f'[{key} "{value}"]' for key, value in changes.items() if value)
    moves = "".join(lines[index:])
    if "Result" in changes:
        # Ignore result-like strings inside PGN comments.
        tokens = re.finditer(r"\{[^}]*\}|[;%][^\n]*|(?<!\S)(1-0|0-1|1/2-1/2|\*)(?!\S)", moves)
        result = next((token for token in tokens if token[1]), None)
        if result:
            moves = moves[:result.start()] + changes["Result"] + moves[result.end():]
        else:
            moves += "\n" + changes["Result"]
    return ("\n".join(tags) + "\n\n" + moves).lstrip()
