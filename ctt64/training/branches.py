"""Render the legal parts of an answer. The written fields own all draft text."""

from PySide6.QtWidgets import QTreeWidgetItem

from .decision import play


def legal_moves(root, tokens):
    board = root.copy()
    moves = []
    for token in tokens:
        try:
            play(board, token, "Variation")
        except ValueError:
            break
        moves.append(board.peek())
    return tuple(moves)


def branch_destination(after, path, lines):
    """Return the reply row and new text, or None for text when following a saved path."""
    available = len(lines)
    for row, (text, note) in enumerate(lines):
        tokens = text.split()
        entered = legal_moves(after, tokens)
        if entered[:len(path)] == path:
            return row, None
        if note.strip():
            continue
        if not tokens and available == len(lines):
            available = row
        if entered == path[:-1] and len(tokens) == len(entered):
            available = row

    board = after.copy()
    tokens = []
    for move in path:
        tokens.append(board.san(move))
        board.push(move)
    return available, " ".join(tokens)


def draw_branches(tree, root, cards, active, position):
    tree.clear()
    selected = None
    for rank, card in enumerate(cards, 1):
        moves = legal_moves(root, [card.move.text().strip()])
        label = root.san(moves[0]) if moves else "Edit move"
        parent = QTreeWidgetItem(tree, [f"{rank}   {label}", card.reason.text()])
        parent.card, parent.path, parent.row = card, moves, 0
        font = parent.font(0)
        font.setBold(True)
        parent.setFont(0, font)
        nodes = {moves: parent}
        if moves:
            after = root.copy()
            after.push(moves[0])
            for row, (line, note) in enumerate(card.lines):
                tokens = line.text().split()
                path = moves
                board = after.copy()
                for move in legal_moves(after, tokens):
                    prefix = path
                    path += (move,)
                    if path not in nodes:
                        node = QTreeWidgetItem(nodes[prefix], [board.san(move), ""])
                        node.card, node.path, node.row = card, path, row
                        nodes[path] = node
                    board.push(move)
                if tokens:
                    node = nodes[path]
                    details = f"Reply {row + 1}   {note.text()}"
                    if len(tokens) >= len(path):
                        details += " · Check notation"
                    node.setText(1, "   ·   ".join(filter(None, (node.text(1), details))))
        if card is active:
            current = tuple(position.move_stack[root.ply():])
            selected = nodes.get(current, parent)
            for node in nodes.values():
                node.setExpanded(True)
    if selected:
        tree.setCurrentItem(selected)
        tree.scrollToItem(selected)
