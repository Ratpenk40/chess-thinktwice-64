"""Render the legal parts of an answer. The written fields own all draft text."""

from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QTreeWidgetItem

from ctt64.ui.appearance import board_svg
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


def draw_branches(tree, root, cards, active, position, *, style=None, expand_all=True):
    def label(board, move):
        dots = "." if board.turn else "..."
        return f"{board.fullmove_number}{dots}  {board.san(move)}"

    tree.clear()
    selected = None
    for rank, card in enumerate(cards, 1):
        moves = legal_moves(root, [card.move.text().strip()])
        move_text = label(root, moves[0]) if moves else "Edit move"
        title = "Final decision" if card.final.isChecked() else "Alternative"
        parent = QTreeWidgetItem(tree, [move_text, f"{rank} · {title}"])
        parent.setToolTip(1, card.reason.text())
        parent.card, parent.path = card, moves
        parent.reply = card.replies[0] if card.replies else None
        nodes = {moves: parent}
        if moves:
            after = root.copy()
            after.push(moves[0])
            for number, reply in enumerate(card.replies, 1):
                tokens = reply.moves.text().split()
                path = moves
                board = after.copy()
                for move in legal_moves(after, tokens):
                    prefix = path
                    path += (move,)
                    if path not in nodes:
                        node = QTreeWidgetItem(nodes[prefix], [label(board, move), ""])
                        node.card, node.path, node.reply = card, path, reply
                        nodes[path] = node
                    board.push(move)
                if tokens:
                    node = nodes[path]
                    details = f"Reply {number}   {reply.note.text()}"
                    if len(tokens) >= len(path):
                        details += " · Check notation"
                    node.setText(1, "   ·   ".join(filter(None, (node.text(1), details))))
        if card is active:
            current = tuple(position.move_stack[root.ply():])
            selected = nodes.get(current, parent)
            if current and current in nodes and not card.strict and not selected.childCount():
                preview = QPixmap()
                preview.loadFromData(board_svg(position, root.turn, style=style, lastmove=current[-1]))
                selected.setIcon(0, QIcon(preview))
        if expand_all or card is active:
            for node in nodes.values():
                node.setExpanded(True)
    tree.layout_cards()
    if selected:
        tree.setCurrentItem(selected)
