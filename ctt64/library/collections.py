"""Local collections keep a stable key even when their display name changes."""

from uuid import uuid4

LOCAL_PGN = "local pgn"


def is_local(player):
    return player == LOCAL_PGN or player.startswith("pgn:")


def collection_name(db, player):
    row = db.execute("SELECT name FROM local_collections WHERE player=?", (player,)).fetchone()
    return row[0] if row else player


def checked_name(db, name, player=None):
    name = name.strip()
    if not name:
        raise ValueError("Enter a collection name.")
    existing = db.execute("SELECT player FROM local_collections WHERE folded=?", (name.casefold(),)).fetchone()
    if existing and existing[0] != player:
        raise ValueError("A local collection with that name already exists.")
    return name


def destination(db, name):
    """Reserve no rows until at least one valid game has been saved."""
    name = name.strip()
    if not name:
        raise ValueError("Enter a collection name.")
    existing = db.execute("SELECT player FROM local_collections WHERE folded=?", (name.casefold(),)).fetchone()
    if existing:
        return existing[0]
    if name.casefold() == LOCAL_PGN and not db.execute(
        "SELECT 1 FROM local_collections WHERE player=?", (LOCAL_PGN,)
    ).fetchone():
        return LOCAL_PGN
    return "pgn:" + uuid4().hex


def create_collection(db, name):
    name = checked_name(db, name)
    key = destination(db, name)
    with db:
        db.execute("INSERT INTO local_collections(player,name,folded) VALUES (?,?,?)",
                   (key, name, name.casefold()))
    return key


def rename_collection(db, player, name):
    name = checked_name(db, name, player)
    with db:
        db.execute("UPDATE local_collections SET name=?, folded=? WHERE player=?", (name, name.casefold(), player))


def delete_collection(db, player):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM local_collections WHERE player=?", (player,)).fetchone():
            raise ValueError("Choose a local collection.")
        if db.execute("SELECT 1 FROM games WHERE player=?", (player,)).fetchone():
            raise ValueError("Move the games out of this collection before deleting it.")
        if db.execute("SELECT 1 FROM sessions WHERE owner=?", (player,)).fetchone():
            raise ValueError("This collection still has training history or unfinished sessions.")
        for table in ("flags", "class_filters", "player_preferences", "local_collections"):
            db.execute(f"DELETE FROM {table} WHERE player=?", (player,))
        db.execute("UPDATE selection SET player='' WHERE player=?", (player,))


def move_games(db, source, target, game_ids):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if source == target or db.execute(
            "SELECT count(*) FROM local_collections WHERE player IN (?,?)", (source, target)
        ).fetchone()[0] != 2:
            raise ValueError("Choose two different local collections.")
        for game_id in game_ids:
            draft = db.execute("""
                SELECT a.session_id FROM attempts a JOIN attempts b USING(session_id)
                WHERE a.game_id=? AND b.status='draft' LIMIT 1
            """, (game_id,)).fetchone()
            if draft:
                raise ValueError(f"Finish or cancel session {draft[0]} before moving this game.")
            if db.execute("""SELECT 1 FROM games WHERE player=? AND game_key=(
                              SELECT game_key FROM games WHERE id=?)""", (target, game_id)).fetchone():
                raise ValueError("A selected game already exists in the destination. No games were moved.")
            result = db.execute("UPDATE games SET player=? WHERE id=? AND player=?", (target, game_id, source))
            if not result.rowcount:
                raise ValueError("The selection changed. Reopen Games and try again.")
