"""COM opponent AI for Gobblet Gobblers."""

from __future__ import annotations

import random
from typing import Any

from game_logic import (
    WIN_LINES,
    can_place_on,
    get_top_piece,
    move_from_board,
    place_from_supply,
    start_move_from_board,
)

COM_PLAYER = 2

CELL_WEIGHT = {0: 28, 1: 12, 2: 28, 3: 14, 4: 55, 5: 14, 6: 28, 7: 12, 8: 28}


def _count_winning_moves(state: dict[str, Any], player: int) -> int:
    count = 0
    for size in [1, 2, 3]:
        if state["supplies"][player][size] <= 0:
            continue
        for cell in range(9):
            if cell in state.get("blockedCells", []):
                continue
            if place_from_supply(state, player, size, cell)["ok"]:
                count += 1
    for from_i in range(9):
        stack = state["board"][from_i]
        if not stack or stack[-1]["player"] != player:
            continue
        sel = start_move_from_board(state, player, from_i)
        if not sel["ok"]:
            continue
        for to_i in range(9):
            if from_i == to_i or to_i in state.get("blockedCells", []):
                continue
            if move_from_board(sel["state"], player, from_i, to_i)["ok"]:
                count += 1
    return count


def _line_pressure(board: list, player: int) -> int:
    score = 0
    for line in WIN_LINES:
        tops = [get_top_piece(board[i]) for i in line]
        mine = sum(1 for t in tops if t and t["player"] == player)
        theirs = sum(1 for t in tops if t and t["player"] != player)
        if mine == 2 and theirs == 0:
            score += 120
        elif mine == 1 and theirs == 0:
            score += 25
        if theirs == 2 and mine == 0:
            score -= 150
    return score


def _gobbled_opponent(before: dict, after: dict, cell: int, player: int) -> bool:
    opponent = 2 if player == 1 else 1
    b_top = get_top_piece(before["board"][cell])
    a_top = get_top_piece(after["board"][cell])
    return bool(b_top and b_top["player"] == opponent and a_top and a_top["player"] == player)


def _score_move(
    before: dict[str, Any],
    after: dict[str, Any],
    player: int,
    target_cell: int,
    size: int,
) -> float:
    opponent = 2 if player == 1 else 1

    if after.get("winner") == player:
        return 100_000
    if after.get("winner") == opponent:
        return -100_000

    score = 0.0
    score += _line_pressure(after["board"], player)
    score -= _line_pressure(after["board"], opponent) * 1.2

    opp_wins = _count_winning_moves(after, opponent)
    score -= opp_wins * 6_000

    my_wins = _count_winning_moves(after, player)
    score += min(my_wins, 4) * 400

    if _gobbled_opponent(before, after, target_cell, player):
        score += 350

    score += CELL_WEIGHT.get(target_cell, 0)
    score += size * 18
    score += random.random() * 30
    return score


def choose_com_action(state: dict[str, Any], player: int = COM_PLAYER) -> dict[str, Any] | None:
    candidates: list[tuple[float, dict[str, Any]]] = []

    for size in [3, 2, 1]:
        if state["supplies"][player][size] <= 0:
            continue
        for cell in range(9):
            if cell in state.get("blockedCells", []):
                continue
            result = place_from_supply(state, player, size, cell)
            if result["ok"]:
                sc = _score_move(state, result["state"], player, cell, size)
                candidates.append((sc, {"kind": "place", "size": size, "cell": cell}))

    for from_i in range(9):
        stack = state["board"][from_i]
        if not stack or stack[-1]["player"] != player:
            continue
        piece_size = stack[-1]["size"]
        sel = start_move_from_board(state, player, from_i)
        if not sel["ok"]:
            continue
        for to_i in range(9):
            if from_i == to_i or to_i in state.get("blockedCells", []):
                continue
            mv = move_from_board(sel["state"], player, from_i, to_i)
            if mv["ok"]:
                sc = _score_move(state, mv["state"], player, to_i, piece_size)
                candidates.append((sc, {"kind": "move", "from": from_i, "to": to_i}))

    if not candidates:
        return None

    candidates.sort(key=lambda x: -x[0])
    best_score = candidates[0][0]
    top = [c for c in candidates if c[0] >= best_score - 80]
    return random.choice(top)[1]
